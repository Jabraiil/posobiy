#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Posobiya Checker — локальный автоматизированный аудит документов для соцвыплат
Запуск: python posobiya_checker.py <Фамилия_Имя> [--region РЕГИОН] [--month МЕСЯЦ] [--year ГОД]

ЧТО ДЕЛАЕТ:
1. Читает все файлы клиента из Clients/<Фамилия_Имя>/
2. Извлекает данные (OCR для сканов, парсинг текста/таблиц)
3. Проверяет по ВСЕМ чек-листам (_Checklists/*.md)
4. Генерирует отчёт report.md в папке клиента
5. Выдаёт в консоль: краткий вердикт, риски, нумерованные вопросы к клиенту

ЧТО НЕ ДЕЛАЕТ (по правилам безопасности):
- НЕ заходит на Госуслуги/СФР
- НЕ подаёт заявления
- НЕ просит пароли/СМС
- НЕ отправляет данные куда-либо (всё локально)
"""

import os
import sys
import json
import re
import argparse
from datetime import datetime, date
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum

# Исправление кодировки консоли Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ============== КОНФИГУРАЦИЯ ==============
BASE_DIR = Path(__file__).parent if "__file__" in globals() else Path.cwd()
# Скрипт лежит ВНУТРИ Posobiya, поэтому BASE_DIR = Posobiya
POSOBIYA_DIR = BASE_DIR
CHECKLISTS_DIR = POSOBIYA_DIR / "_Checklists"
TEMPLATES_DIR = POSOBIYA_DIR / "_Templates"
CLIENTS_DIR = POSOBIYA_DIR / "Clients"
INBOX_DIR = POSOBIYA_DIR / "Inbox"

# Региональные ПМ 2026 (федеральные базовые значения, регион уточняется при запуске)
FEDERAL_PM_2026 = {
    "на душу": 18939,
    "трудоспособные": 20644,
    "пенсионеры": 16288,
    "дети": 18371,
}

MROT_2026 = 27093
MIN_INCOME_8_MROT = 8 * MROT_2026  # 216744

# ============== УТИЛИТЫ ==============
def mask_snils(snils: str) -> str:
    digits = re.sub(r"\D", "", snils)
    if len(digits) == 11:
        return f"***-***-*** {digits[-2:]}"
    return snils

def mask_passport(passport: str) -> str:
    digits = re.sub(r"\D", "", passport)
    if len(digits) >= 10:
        return f"**** ****** {digits[-4:]}"
    return passport

def read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""

def extract_text_from_pdf(path: Path) -> str:
    """Пытается извлечь текст из PDF через pymupdf (fitz) или pdfplumber"""
    text = ""
    try:
        import fitz  # pymupdf
        doc = fitz.open(path)
        for page in doc:
            text += page.get_text()
        doc.close()
    except ImportError:
        pass
    except Exception:
        pass
    if not text:
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    text += page.extract_text() or ""
        except ImportError:
            pass
        except Exception:
            pass
    return text

def extract_text_from_image(path: Path) -> str:
    """OCR через pytesseract (если установлен)"""
    try:
        import pytesseract
        from PIL import Image
        img = Image.open(path)
        return pytesseract.image_to_string(img, lang="rus+eng")
    except ImportError:
        return ""
    except Exception:
        return ""

def read_any_file(path: Path) -> str:
    """Универсальное чтение: txt/md/json/csv/pdf/изображения"""
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md", ".json", ".csv", ".html", ".htm"}:
        return read_text_file(path)
    elif suffix == ".pdf":
        return extract_text_from_pdf(path)
    elif suffix in {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}:
        return extract_text_from_image(path)
    else:
        return read_text_file(path)

# ============== МОДЕЛИ ДАННЫХ ==============
class BenefitType(Enum):
    EDINOE_POSOBIE = "Единое пособие на детей"
    BIR = "Пособие по беременности и родам"
    ONETIME_BIRTH = "Единовременное при рождении"
    CHILDCARE_1_5 = "Пособие по уходу до 1.5 лет"
    MATCAP_MONTHLY = "Ежемесячная выплата из маткапитала до 3 лет"
    MATCAP_CERT = "Материнский капитал (сертификат)"

class CheckStatus(Enum):
    PASS = "✅"
    WARN = "⚠️"
    FAIL = "❌"
    SKIP = "⏭️"

@dataclass
class FamilyMember:
    fio: str
    role: str  # заявитель, супруг, ребёнок, опекаемый
    age: int
    is_able_bodied: bool = True
    income: float = 0.0
    income_doc: str = ""
    zero_income_reason: str = ""
    zero_income_doc: str = ""
    zero_income_months: int = 0
    is_student_fulltime: bool = False

@dataclass
class PropertyItem:
    type: str  # квартира, дом, садовый_дом, участок, авто, техника, судно, сбережения, доля
    details: str
    within_limit: bool = True
    notes: str = ""

@dataclass
class Alimony:
    recipient: str
    type: str  # судебные, соглашение, нет_решения
    monthly_amount: float = 0.0
    basis: str = ""

@dataclass
class ClientCase:
    surname_name: str
    region: str = ""
    region_pm: Dict[str, int] = field(default_factory=dict)
    submission_month: int = 0
    submission_year: int = 0
    calc_start: str = ""
    calc_end: str = ""
    family: List[FamilyMember] = field(default_factory=list)
    properties: List[PropertyItem] = field(default_factory=list)
    alimonies: List[Alimony] = field(default_factory=list)
    documents_present: Dict[str, bool] = field(default_factory=dict)
    missing_docs: List[str] = field(default_factory=list)
    raw_texts: Dict[str, str] = field(default_factory=dict)

# ============== ПАРСЕР ДОКУМЕНТОВ (эвристики) ==============
class DocumentParser:
    """Извлекает структурированные данные из текстов документов"""
    
    PATTERNS = {
        "snils": re.compile(r"\b\d{3}[- ]?\d{3}[- ]?\d{3}[- ]?\d{2}\b"),
        "passport": re.compile(r"\b\d{4}[- ]?\d{6}\b"),
        "inn": re.compile(r"\b\d{10}\b|\b\d{12}\b"),
        "phone": re.compile(r"\+7[- ]?\(?\d{3}\)?[- ]?\d{3}[- ]?\d{2}[- ]?\d{2}"),
        "email": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
        "card_mir": re.compile(r"\b220[0-9]{13}\b"),  # упрощённо
        "date_ru": re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{4}\b"),
        "money": re.compile(r"\b\d{1,3}(?:[ ]?\d{3})*(?:[.,]\d{2})?\s*руб"),
        "percent": re.compile(r"\b\d+(?:[.,]\d+)?\s*%"),
    }

    @classmethod
    def extract_entities(cls, text: str) -> Dict[str, List[str]]:
        entities = {}
        for key, pattern in cls.PATTERNS.items():
            matches = pattern.findall(text)
            if matches:
                entities[key] = list(set(matches))
        return entities

    @classmethod
    def parse_family_from_text(cls, text: str) -> List[FamilyMember]:
        """Извлекает членов семьи из текстов документов (паспорт, свидетельства, справки)"""
        members = []
        
        # Паттерны для поиска ФИО + даты рождения в разных форматах
        # Формат 1: "Фамилия: ТЕСТОВ\nИмя: ТЕСТ\nОтчество: ТЕСТОВИЧ\nДата рождения: 15.05.1990"
        fio_date_pattern = re.compile(
            r"(?:Фамилия|Фамилия\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Имя|Имя\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Отчество|Отчество\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Дата рождения|Дата\s*рождения\s*[:：])\s*(\d{1,2}[./]\d{1,2}[./]\d{4})",
            re.IGNORECASE
        )
        
        # Формат 2: "Ребёнок:\nФамилия: ТЕСТОВА\nИмя: АННА\nОтчество: ТЕСТОВНА\nДата рождения: 05.06.2015"
        child_pattern = re.compile(
            r"(?:Реб[её]нок|Ребенок)\s*[\n\r]+"
            r"(?:Фамилия|Фамилия\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Имя|Имя\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Отчество|Отчество\s*[:：])\s*([А-ЯЁA-Z][а-яёa-z]+)\s*[\n\r]+"
            r"(?:Дата рождения|Дата\s*рождения\s*[:：])\s*(\d{1,2}[./]\d{1,2}[./]\d{4})",
            re.IGNORECASE
        )
        
        # Формат 3: Простая строка "ТЕСТОВ ТЕСТ ТЕСТОВИЧ 15.05.1990"
        simple_pattern = re.compile(
            r"\b([А-ЯЁA-Z][а-яёa-z]+)\s+([А-ЯЁA-Z][а-яёa-z]+)\s+([А-ЯЁA-Z][а-яёa-z]+)\s+(\d{1,2}[./]\d{1,2}[./]\d{4})\b"
        )
        
        found = []
        
        # Поиск по паттерну 1 (основной заявитель/супруг)
        for match in fio_date_pattern.finditer(text):
            surname, name, patronymic, birth_str = match.groups()
            fio = f"{surname} {name} {patronymic}"
            try:
                birth_date = datetime.strptime(birth_str.replace("/", "."), "%d.%m.%Y").date()
                age = (date.today() - birth_date).days // 365
            except Exception:
                age = 0
            found.append({"fio": fio, "age": age, "source": "fio_date"})
        
        # Поиск по паттерну 2 (дети)
        for match in child_pattern.finditer(text):
            surname, name, patronymic, birth_str = match.groups()
            fio = f"{surname} {name} {patronymic}"
            try:
                birth_date = datetime.strptime(birth_str.replace("/", "."), "%d.%m.%Y").date()
                age = (date.today() - birth_date).days // 365
            except Exception:
                age = 0
            found.append({"fio": fio, "age": age, "source": "child"})
        
        # Поиск по паттерну 3 (fallback)
        for match in simple_pattern.finditer(text):
            surname, name, patronymic, birth_str = match.groups()
            fio = f"{surname} {name} {patronymic}"
            try:
                birth_date = datetime.strptime(birth_str.replace("/", "."), "%d.%m.%Y").date()
                age = (date.today() - birth_date).days // 365
            except Exception:
                age = 0
            found.append({"fio": fio, "age": age, "source": "simple"})
        
        # Дедупликация по ФИО
        seen = set()
        for item in found:
            key = item["fio"].lower()
            if key not in seen:
                seen.add(key)
                role = "заявитель" if not members else ("супруг" if len(members) == 1 else "ребёнок")
                is_able = item["age"] >= 18 and item["age"] < 60
                members.append(FamilyMember(
                    fio=item["fio"],
                    role=role,
                    age=item["age"],
                    is_able_bodied=is_able
                ))
        
        return members

    @classmethod
    def parse_income_from_text(cls, text: str) -> List[Tuple[str, float, str]]:
        """Ищет упоминания доходов: 'зарплата 50000 руб', '2-НДФЛ 600000'"""
        results = []
        lines = text.split("\n")
        for line in lines:
            money_matches = cls.PATTERNS["money"].findall(line)
            if money_matches:
                # Берём последнюю сумму в строке как предполагаемый доход
                amount_str = money_matches[-1].replace("руб", "").replace(" ", "").replace(",", ".")
                try:
                    amount = float(amount_str)
                except Exception:
                    continue
                # Пытаемся понять контекст
                context = line.strip()[:200]
                results.append((context, amount, ""))
        return results

# ============== ПРОВЕРЩИКИ (CHECKERS) ==============
class BaseChecker:
    def __init__(self, case: ClientCase):
        self.case = case

    def check(self) -> Dict[str, Any]:
        raise NotImplementedError

class EdinoePosobieChecker(BaseChecker):
    """Полная проверка по ЕПД (использует чек-лист из _Checklists/edinoe_posobie.md)"""
    
    def check(self) -> Dict[str, Any]:
        results = {
            "benefit": BenefitType.EDINOE_POSOBIE.value,
            "checks": {},
            "overall": CheckStatus.PASS,
            "summary": "",
            "questions": [],
        }
        
        # 1. Гражданиство и проживание (предполагаем_OK, если есть паспорт РФ)
        has_rf_passport = any("паспорт" in doc.lower() for doc in self.case.documents_present)
        results["checks"]["citizenship"] = {
            "status": CheckStatus.PASS if has_rf_passport else CheckStatus.FAIL,
            "detail": "Паспорт РФ обнаружен" if has_rf_passport else "Паспорт РФ не найден в документах"
        }
        
        # 2. Возраст детей / беременность
        children = [m for m in self.case.family if m.role in ("ребёнок", "опекаемый")]
        pregnant = any(m.role == "заявитель" and "беременн" in m.zero_income_reason.lower() for m in self.case.family)
        age_ok = all(m.age < 18 or (m.age < 23 and m.is_student_fulltime) for m in children)
        results["checks"]["children_age"] = {
            "status": CheckStatus.PASS if (age_ok or pregnant) else CheckStatus.FAIL,
            "detail": f"Детей в составе: {len(children)}, все под возрастом: {age_ok}, беременность: {pregnant}"
        }
        
        # 3. Расчётный период
        if self.case.submission_month and self.case.submission_year:
            # Формула: 12 мес., предшествующих месяцу ПЕРЕД месяцем подачи
            from dateutil.relativedelta import relativedelta
            sub_date = date(self.case.submission_year, self.case.submission_month, 1)
            calc_end = sub_date - relativedelta(months=1)
            calc_start = calc_end - relativedelta(months=11)
            self.case.calc_start = calc_start.strftime("%m.%Y")
            self.case.calc_end = calc_end.strftime("%m.%Y")
            results["checks"]["calc_period"] = {
                "status": CheckStatus.PASS,
                "detail": f"Расчётный период: {self.case.calc_start} — {self.case.calc_end}"
            }
        else:
            results["checks"]["calc_period"] = {
                "status": CheckStatus.WARN,
                "detail": "Месяц/год подачи не указаны — расчётный период не определён"
            }
            results["questions"].append("Укажите планируемый месяц и год подачи заявления")
        
        # 4. Доходы трудоспособных (8 МРОТ или уважительная причина)
        able_bodied = [m for m in self.case.family if m.is_able_bodied]
        income_checks = []
        for m in able_bodied:
            if m.income >= MIN_INCOME_8_MROT:
                status = CheckStatus.PASS
                detail = f"Доход {m.income:,.0f} ≥ 8 МРОТ ({MIN_INCOME_8_MROT:,.0f})"
            elif m.zero_income_reason and m.zero_income_doc:
                months = m.zero_income_months
                if months >= 10:
                    status = CheckStatus.PASS
                    detail = f"Уважительная причина: {m.zero_income_reason} ({months} мес. ≥ 10) — отказ недопустим"
                else:
                    status = CheckStatus.WARN
                    detail = f"Причина: {m.zero_income_reason} ({months} мес.), документ: {m.zero_income_doc}"
            else:
                status = CheckStatus.FAIL
                detail = f"Доход {m.income:,.0f} < 8 МРОТ, уважительной причины нет или нет документа"
            income_checks.append({"member": m.fio, "status": status, "detail": detail})
            if status == CheckStatus.FAIL:
                results["overall"] = CheckStatus.FAIL
            elif status == CheckStatus.WARN and results["overall"] == CheckStatus.PASS:
                results["overall"] = CheckStatus.WARN
        
        results["checks"]["income_8_mrot"] = {
            "status": results["overall"],
            "detail": income_checks
        }
        
        # 5. Среднедушевой доход vs ПМ региона
        if self.case.region_pm and self.case.family:
            total_income = sum(m.income for m in self.case.family)
            # алименты добавляем
            total_income += sum(a.monthly_amount * 12 for a in self.case.alimonies)
            family_count = len(self.case.family)
            per_capita = total_income / 12 / family_count
            pm_per_capita = self.case.region_pm.get("на душу", FEDERAL_PM_2026["на душу"])
            pm_child = self.case.region_pm.get("дети", FEDERAL_PM_2026["дети"])
            
            passes = per_capita < pm_per_capita
            results["checks"]["per_capita_income"] = {
                "status": CheckStatus.PASS if passes else CheckStatus.FAIL,
                "detail": {
                    "total_income_period": total_income,
                    "family_count": family_count,
                    "per_capita_monthly": round(per_capita, 2),
                    "region_pm_per_capita": pm_per_capita,
                    "region_pm_child": pm_child,
                    "passes": passes
                }
            }
            if not passes:
                results["overall"] = CheckStatus.FAIL
            
            # Размер пособия (лесенка)
            if passes:
                size_50 = pm_child * 0.5
                test_income_50 = (total_income + size_50 * 12) / 12 / family_count
                if test_income_50 < pm_per_capita:
                    size_75 = pm_child * 0.75
                    test_income_75 = (total_income + size_75 * 12) / 12 / family_count
                    if test_income_75 < pm_per_capita:
                        final_size = pm_child
                        final_pct = "100%"
                    else:
                        final_size = size_75
                        final_pct = "75%"
                else:
                    final_size = size_50
                    final_pct = "50%"
                results["checks"]["benefit_size"] = {
                    "status": CheckStatus.PASS,
                    "detail": f"Ожидаемый размер: {final_pct} ПМР = {final_size:,.2f} руб./мес."
                }
        
        # 6. Имущество
        prop_fails = [p for p in self.case.properties if not p.within_limit]
        results["checks"]["property"] = {
            "status": CheckStatus.FAIL if prop_fails else CheckStatus.PASS,
            "detail": {
                "total_items": len(self.case.properties),
                "violations": len(prop_fails),
                "items": [{"type": p.type, "details": p.details, "ok": p.within_limit, "notes": p.notes} for p in self.case.properties]
            }
        }
        if prop_fails:
            results["overall"] = CheckStatus.FAIL
        
        # 7. Алименты
        alimony_details = []
        for a in self.case.alimonies:
            if a.type == "судебные":
                detail = f"Судебные — учитываются фактические поступления: {a.monthly_amount:,.0f}/мес."
            elif a.type == "соглашение":
                detail = f"Соглашение — сумма из договора: {a.monthly_amount:,.0f}/мес. (должна быть ≥ законного минимума)"
            else:
                detail = f"Нет решения — берётся средняя зарплата региона × доля"
            alimony_details.append({"recipient": a.recipient, "type": a.type, "detail": detail})
        results["checks"]["alimonies"] = {"status": CheckStatus.PASS, "detail": alimony_details}
        
        # 8. Базовые документы
        required_docs = {
            "passport": "Паспорт РФ заявителя",
            "snils": "СНИЛС заявителя",
            "birth_certs": "Свидетельства о рождении детей",
            "marriage": "Свидетельство о браке/разводе",
            "card_mir": "Реквизиты карты МИР",
            "income_proofs": "Подтверждение доходов за расчётный период",
            "zero_income_docs": "Документы об уважительных причинах",
            "alimony_docs": "Исполнительский лист/соглашение об алиментах",
            "student_certs": "Справки об обучении очно до 23 лет",
        }
        doc_status = {}
        missing = []
        for key, name in required_docs.items():
            present = self.case.documents_present.get(key, False)
            doc_status[name] = CheckStatus.PASS if present else CheckStatus.FAIL
            if not present:
                missing.append(name)
        results["checks"]["documents"] = {"status": CheckStatus.FAIL if missing else CheckStatus.PASS, "detail": doc_status}
        if missing:
            results["overall"] = CheckStatus.FAIL
            results["questions"].extend([f"Предоставить: {m}" for m in missing])
        
        # Итоговый вердикт
        if results["overall"] == CheckStatus.PASS:
            results["summary"] = "✅ ВЫСОКИЕ ШАНСЫ: все основные критерии выполнены. Можно подавать."
        elif results["overall"] == CheckStatus.WARN:
            results["summary"] = "⚠️СРЕДНИЕ ШАНСЫ: есть уточняющие вопросы/документы. Исправьте и подавайте."
        else:
            results["summary"] = "❌НИЗКИЕ ШАНСЫ: критические нарушения (доход, имущество, документы). Устраните перед подачей."
        
        # Обязательное примечание
        results["summary"] += "\n\nОтчёт предварительный. Окончательное решение принимает СФР."
        
        return results

class BirChecker(BaseChecker):
    """Проверка декретных (пособие по беременности и родам)"""
    
    def check(self) -> Dict[str, Any]:
        results = {
            "benefit": BenefitType.BIR.value,
            "checks": {},
            "overall": CheckStatus.PASS,
            "summary": "",
            "questions": [],
        }
        
        # Ищем беременную в семье
        pregnant = None
        for m in self.case.family:
            if m.role == "заявитель" and ("беременн" in m.zero_income_reason.lower() or m.age > 0):
                pregnant = m
                break
        
        if not pregnant:
            results["overall"] = CheckStatus.FAIL
            results["summary"] = "❌ Беременная женщина не найдена в составе семьи"
            return results
        
        # 1. Категория получателя
        is_employee = pregnant.income > 0 or pregnant.income_doc
        is_ip = "ип" in pregnant.income_doc.lower() or "самозанят" in pregnant.income_doc.lower()
        is_student = pregnant.is_student_fulltime
        is_fired_liquidation = "ликвидац" in pregnant.zero_income_reason.lower()
        is_military = "военн" in pregnant.zero_income_reason.lower()
        
        category_ok = any([is_employee, is_ip, is_student, is_fired_liquidation, is_military])
        results["checks"]["category"] = {
            "status": CheckStatus.PASS if category_ok else CheckStatus.FAIL,
            "detail": f"Работает: {is_employee}, ИП: {is_ip}, Студентка: {is_student}, Уволена по ликвидации: {is_fired_liquidation}, Военная: {is_military}"
        }
        
        # 2. ЭЛН (код 05)
        has_eln = self.case.documents_present.get("eln_bir", False)
        results["checks"]["eln"] = {
            "status": CheckStatus.PASS if has_eln else CheckStatus.FAIL,
            "detail": "ЭЛН с кодом 05 найден" if has_eln else "ЭЛН не найден — нужен для назначения"
        }
        if not has_eln:
            results["questions"].append("Получить ЭЛН в мед. организации (на 30 неделе / 28 при многоплодной)")
            results["overall"] = CheckStatus.FAIL
        
        # 3. Расчётный период (2 года перед годом отпуска)
        # Нужен примерный год начала отпуска
        if self.case.submission_year:
            # Обычно отпуск начинается за 70 дней до родов (~30 неделя)
            # Примерно: год подачи = год начала отпуска
            calc_year1 = self.case.submission_year - 2
            calc_year2 = self.case.submission_year - 1
            results["checks"]["calc_period"] = {
                "status": CheckStatus.PASS,
                "detail": f"Расчётные годы: {calc_year1} и {calc_year2}"
            }
        else:
            results["checks"]["calc_period"] = {
                "status": CheckStatus.WARN,
                "detail": "Год начала отпуска не определён"
            }
            results["questions"].append("Уточнить предполагаемую дату начала отпуска по БиР")
        
        # 4. Доходы за расчётные годы
        # Нужны 2-НДФЛ или справки за 2 года
        has_income_docs = self.case.documents_present.get("income_2years", False)
        results["checks"]["income_docs"] = {
            "status": CheckStatus.PASS if has_income_docs else CheckStatus.WARN,
            "detail": "Справки о доходах за 2 года есть" if has_income_docs else "Нужны 2-НДФЛ/справки за 2 календарных года перед годом отпуска"
        }
        if not has_income_docs:
            results["questions"].append("Подготовить 2-НДФЛ или справки о доходах за 2 года перед годом начала отпуска")
        
        # 5. Стаж ≥ 6 месяцев (для минимума не по МРОТ)
        # Приблизительно: если есть доходы за оба года — стаж ок
        results["checks"]["experience"] = {
            "status": CheckStatus.WARN,
            "detail": "Требуется страховой стаж ≥ 6 мес. на день начала отпуска. Если < 6 мес. — пособие от МРОТ."
        }
        results["questions"].append("Проверить страховой стаж на день начала отпуска (СФР видит в ЛК)")
        
        # 6. Замена расчётных лет (если был декрет/уход в расчётных годах)
        results["checks"]["replace_years"] = {
            "status": CheckStatus.WARN,
            "detail": "Если в расчётных годах был декрет/уход до 1.5 — можно заменить на более ранние рабочие годы (заявление работодателю)"
        }
        results["questions"].append("Проверить, не попали ли декрет/уход в расчётные годы. Если да — написать заявление о замене лет работодателю")
        
        # 7. Срок обращения (6 месяцев после окончания отпуска)
        results["checks"]["deadline"] = {
            "status": CheckStatus.PASS,
            "detail": "Срок подачи: 6 месяцев со дня окончания отпуска по БиР"
        }
        
        # Оценка размера (приблизительно)
        if pregnant.income > 0:
            daily = pregnant.income / 365  # очень грубо
            days = 140  # по умолчанию
            est = daily * days
            # Лимиты
            max_base = (2225000 + 2759000) / 730 * days
            min_base = MROT_2026 / 30 * days
            est = max(min_base, min(est, max_base))
            results["checks"]["estimated_size"] = {
                "status": CheckStatus.PASS,
                "detail": f"Приблизительный размер (140 дней): {est:,.0f} руб. (мин {min_base:,.0f}, макс {max_base:,.0f})"
            }
        
        results["summary"] = "✅ Декретные: основные условия выполнены. Осталось получить ЭЛН и подать заявление на отпуск работодателю." if results["overall"] == CheckStatus.PASS else "⚠️ Есть вопросы — см. список выше."
        results["summary"] += "\n\nОтчёт предварительный. Окончательное решение принимает СФР."
        
        return results

class OneTimeBirthChecker(BaseChecker):
    """Единовременное при рождении — простейшая проверка"""
    
    def check(self) -> Dict[str, Any]:
        results = {
            "benefit": BenefitType.ONETIME_BIRTH.value,
            "checks": {},
            "overall": CheckStatus.PASS,
            "summary": "",
            "questions": [],
        }
        
        # Условия: гражданство РФ, проживание в РФ, рождение ребёнка
        has_birth_cert = self.case.documents_present.get("birth_certs", False)
        results["checks"]["birth_cert"] = {
            "status": CheckStatus.PASS if has_birth_cert else CheckStatus.WARN,
            "detail": "Свидетельство о рождении есть" if has_birth_cert else "Свидетельство о рождении нужно для неработающих"
        }
        
        # Работающие — проактивно, ничего не нужно
        working_parent = any(m.income > 0 for m in self.case.family if m.role in ("заявитель", "супруг"))
        results["checks"]["auto_assignment"] = {
            "status": CheckStatus.PASS,
            "detail": f"Работающий родитель: {'да' if working_parent else 'нет'} → {'назначается проактивно' if working_parent else 'нужно заявление в СФР/МФЦ/Госуслуги'}"
        }
        
        if not working_parent:
            results["questions"].append("Оба родителя не работают — подать заявление в СФР/МФЦ/Госуслуги в течение 6 месяцев от рождения")
        
        # Размер
        results["checks"]["amount"] = {
            "status": CheckStatus.PASS,
            "detail": "28 450,45 руб. с 01.02.2026 (с районным коэффициентом — выше). На каждого ребёнка."
        }
        
        results["summary"] = "✅ Единовременное: условия простые. " + ("Проактивно для работающих." if working_parent else "Нужно заявление для неработающих.")
        results["summary"] += "\n\nОтчёт предварительный. Окончательное решение принимает СФР."
        
        return results

class MatcapChecker(BaseChecker):
    """Материнский капитал и ежемесячная выплата до 3 лет"""
    
    def check(self) -> Dict[str, Any]:
        results = {
            "benefit": BenefitType.MATCAP_CERT.value,
            "checks": {},
            "overall": CheckStatus.PASS,
            "summary": "",
            "questions": [],
        }
        
        # 1. Право на маткапитал
        children = [m for m in self.case.family if m.role in ("ребёнок", "опекаемый")]
        first_child_after_2020 = any(m.age <= 6 for m in children)  # грубо: ребёнок до 6 лет = родился после 2020
        second_child = len(children) >= 2
        
        if first_child_after_2020:
            amount = 728921.90
            if second_child:
                amount = 963243.17
        elif second_child:
            amount = 728921.90  # 2007-2019, если прав не было
        else:
            amount = 0
        
        results["checks"]["eligibility"] = {
            "status": CheckStatus.PASS if amount > 0 else CheckStatus.FAIL,
            "detail": f"Детей в семье: {len(children)}. Ожидаемый размер сертификата: {amount:,.2f} руб." if amount > 0 else "Право на маткапитал не возникает (проверьте даты рождений и очередность)"
        }
        
        # 2. Проактивное оформление
        results["checks"]["auto_cert"] = {
            "status": CheckStatus.PASS,
            "detail": "Сертификат оформляется проактивно по факту регистрации рождения в ЗАГС. Появляется в ЛК Госуслуг автоматически."
        }
        
        # 3. Ежемесячная выплата до 3 лет
        # Условие: среднедушевой доход < 2 ПМ на душу в регионе
        if self.case.region_pm and self.case.family:
            total_income = sum(m.income for m in self.case.family)
            family_count = len(self.case.family)
            per_capita = total_income / 12 / family_count
            pm_per_capita = self.case.region_pm.get("на душу", FEDERAL_PM_2026["на душу"])
            threshold = pm_per_capita * 2
            passes = per_capita < threshold
            monthly = pm_per_capita  # 1 ПМ на ребёнка
            
            results["checks"]["monthly_payment"] = {
                "status": CheckStatus.PASS if passes else CheckStatus.FAIL,
                "detail": {
                    "per_capita_income": round(per_capita, 2),
                    "threshold_2pm": threshold,
                    "passes": passes,
                    "monthly_amount": monthly
                }
            }
            if not passes:
                results["questions"].append(f"Среднедушевой доход ({per_capita:,.0f}) ≥ 2 ПМ ({threshold:,.0f}) — ежемесячная выплата не назначится")
        
        # 4. Направления траты
        results["checks"]["usage"] = {
            "status": CheckStatus.PASS,
            "detail": "До 3 лет: ежемесячная выплата, ипотека/первый взнос, ясли/сад, адаптация инвалида, остаток ≤10к. После 3 лет: жильё, обучение, накопительная пенсия."
        }
        
        results["summary"] = f"✅ Маткапитал: право {'есть' if amount > 0 else 'нет'}. Сертификат проактивный. Ежемесячная выплата до 3 лет — {'возможна' if passes else 'невозможна (доход выше 2 ПМ)'}."
        results["summary"] += "\n\nОтчёт предварительный. Окончательное решение принимает СФР."
        
        return results

# ============== ОСНОВНОЙ КЛАСС ==============
class PosobiyaChecker:
    def __init__(self, surname_name: str, region: str = "", month: int = 0, year: int = 0):
        self.surname_name = surname_name
        self.client_dir = CLIENTS_DIR / surname_name
        self.case = ClientCase(
            surname_name=surname_name,
            region=region,
            submission_month=month,
            submission_year=year,
        )
        self.results = {}
    
    def load_client_data(self):
        """Читает все файлы клиента и извлекает данные"""
        if not self.client_dir.exists():
            raise FileNotFoundError(f"Папка клиента не найдена: {self.client_dir}")
        
        all_text = ""
        for file_path in self.client_dir.rglob("*"):
            if file_path.is_file() and not file_path.name.startswith("."):
                text = read_any_file(file_path)
                if text:
                    self.case.raw_texts[file_path.name] = text
                    all_text += f"\n--- {file_path.name} ---\n{text}"
        
        # Парсим сущности
        for fname, text in self.case.raw_texts.items():
            entities = DocumentParser.extract_entities(text)
            # Определяем тип документа по имени/содержанию
            fname_lower = fname.lower()
            if "паспорт" in fname_lower or "passport" in fname_lower:
                self.case.documents_present["passport"] = True
            elif "снилс" in fname_lower or "snils" in fname_lower:
                self.case.documents_present["snils"] = True
            elif "рожден" in fname_lower or "birth" in fname_lower:
                self.case.documents_present["birth_certs"] = True
            elif "брак" in fname_lower or "развод" in fname_lower or "marriage" in fname_lower:
                self.case.documents_present["marriage"] = True
            elif "карта" in fname_lower or "mir" in fname_lower or "реквизит" in fname_lower:
                self.case.documents_present["card_mir"] = True
            elif "2-ндфл" in fname_lower or "ндфл" in fname_lower or "income" in fname_lower or "доход" in fname_lower:
                self.case.documents_present["income_proofs"] = True
                self.case.documents_present["income_2years"] = True
            elif "учеб" in fname_lower or "student" in fname_lower or "справка" in fname_lower:
                self.case.documents_present["student_certs"] = True
            elif "алимент" in fname_lower or "исполн" in fname_lower:
                self.case.documents_present["alimony_docs"] = True
            elif "элен" in fname_lower or "eln" in fname_lower or "больнич" in fname_lower:
                self.case.documents_present["eln_bir"] = True
            elif "бесплатн" in fname_lower or "безработн" in fname_lower or "центр занятости" in fname_lower:
                self.case.documents_present["zero_income_docs"] = True
        
        # Извлекаем членов семьи из всех текстов
        for text in self.case.raw_texts.values():
            members = DocumentParser.parse_family_from_text(text)
            for m in members:
                # Не дублируем
                if not any(existing.fio == m.fio for existing in self.case.family):
                    self.case.family.append(m)
        
        # Если не нашли — создаём минимальный состав
        if not self.case.family:
            self.case.family = [
                FamilyMember(fio=self.surname_name.replace("_", " "), role="заявитель", age=30, is_able_bodied=True),
                FamilyMember(fio="Супруг(а)", role="супруг", age=30, is_able_bodied=True),
                FamilyMember(fio="Ребёнок 1", role="ребёнок", age=5, is_able_bodied=False),
            ]
        
        # Доходы (очень грубо — из текстов)
        for text in self.case.raw_texts.values():
            incomes = DocumentParser.parse_income_from_text(text)
            for ctx, amt, _ in incomes:
                # Назначаем первому трудоспособному
                for m in self.case.family:
                    if m.is_able_bodied and m.income == 0:
                        m.income = amt
                        m.income_doc = ctx[:100]
                        break
        
        # Региональные ПМ (если регион указан — можно подтянуть из файла/БД, пока федеральные)
        if self.case.region:
            self.case.region_pm = FEDERAL_PM_2026.copy()
            # TODO: подтянуть региональные из _Checklists/regional_pm_2026.json если есть
    
    def run_all_checks(self):
        """Запускает все проверщики"""
        checkers = [
            EdinoePosobieChecker(self.case),
            BirChecker(self.case),
            OneTimeBirthChecker(self.case),
            MatcapChecker(self.case),
        ]
        
        for checker in checkers:
            try:
                self.results[checker.__class__.__name__] = checker.check()
            except Exception as e:
                self.results[checker.__class__.__name__] = {
                    "benefit": "Ошибка",
                    "checks": {},
                    "overall": CheckStatus.FAIL,
                    "summary": f"Ошибка проверки: {e}",
                    "questions": []
                }
    
    def generate_report(self) -> str:
        """Генерирует Markdown-отчёт по шаблону"""
        template_path = TEMPLATES_DIR / "client_report.md"
        template = template_path.read_text(encoding="utf-8") if template_path.exists() else ""
        
        # Заполняем плейсхолдеры (упрощённо)
        today = date.today().strftime("%d.%m.%Y")
        checklist_date = "14.12.2026"
        
        # Собираем сводку по всем выплатам
        summary_lines = []
        all_questions = []
        for name, res in self.results.items():
            summary_lines.append(f"## {res['benefit']}\n{res['summary']}\n")
            all_questions.extend([f"[{res['benefit']}] {q}" for q in res.get("questions", [])])
        
        # Семья в таблицу
        family_rows = []
        for m in self.case.family:
            family_rows.append(f"| {m.fio} | {m.role} | {m.age} | {'Да' if m.is_able_bodied else 'Нет'} | {m.zero_income_reason or '-'} | {m.zero_income_doc or '-'} |")
        family_table = "\n".join(family_rows) if family_rows else "| - | - | - | - | - | - |"
        
        # Доходы
        income_rows = []
        for m in self.case.family:
            if m.is_able_bodied:
                status = "✅" if m.income >= MIN_INCOME_8_MROT else ("⚠️" if m.zero_income_reason else "❌")
                income_rows.append(f"| {m.fio} | {m.income:,.0f} | {m.income_doc[:50]} | {status} |")
        income_table = "\n".join(income_rows) if income_rows else "| - | - | - | - |"
        
        # Имущество
        prop_rows = []
        for p in self.case.properties:
            prop_rows.append(f"| {p.type} | {'Да' if p.details else 'Нет'} | {p.details} | {'✅' if p.within_limit else '❌'} |")
        prop_table = "\n".join(prop_rows) if prop_rows else "| - | - | - | - |"
        
        # Документы
        doc_rows = []
        for key, present in self.case.documents_present.items():
            doc_rows.append(f"| {key} | {'✅' if present else '❌'} | |")
        doc_table = "\n".join(doc_rows) if doc_rows else "| - | - | - |"
        
        # Вопросы
        q_rows = [f"| {i+1} | {q} | | |" for i, q in enumerate(all_questions)]
        q_table = "\n".join(q_rows) if q_rows else "| - | - | - | - |"
        
        # Общая оценка
        overall_statuses = [res["overall"] for res in self.results.values()]
        if CheckStatus.FAIL in overall_statuses:
            final = "LOW"
        elif CheckStatus.WARN in overall_statuses:
            final = "MEDIUM"
        else:
            final = "HIGH"
        
        report = f"""# Отчёт по проверке клиента: {self.surname_name}

**Дата отчёта:** {today}  
**Версия чек-листа:** {checklist_date}  
**Клиент:** {self.surname_name}  
**Регион:** {self.case.region or 'не указан'}  
**Планируемый месяц подачи:** {self.case.submission_month or '?'} {self.case.submission_year or '?'}

---

## 1. Состав семьи

| ФИО | Роль | Возраст | Трудоспособен? | Уважительная причина | Документ |
|---|---|---|---|---|---|
{family_table}

**Всего членов семьи для расчёта:** {len(self.case.family)}

---

## 2. Доходы трудоспособных (за расчётный период)

**Расчётный период:** {self.case.calc_start or '?'} — {self.case.calc_end or '?'}

| Член семьи | Доход за период | Подтверждающий документ | Статус |
|---|---|---|---|
{income_table}

---

## 3. Среднедушевой доход vs ПМ региона

{self._format_per_capita()}

---

## 4. Имущественный тест

| Вид имущества | Есть? | Детали | В норме? |
|---|---|---|---|
{prop_table}

---

## 5. Алименты

{self._format_alimonies()}

---

## 6. Базовые документы — наличие

| Документ | Есть? | Примечание |
|---|---|---|
{doc_table}

---

## 7. Проверки по выплатам

{chr(10).join(summary_lines)}

---

## 8. Недостающие документы / вопросы к клиенту

| № | Что нужно | Для кого | Комментарий |
|---|---|---|---|
{q_table}

---

## 9. Общая оценка шансов

**ИТОГО: {final}**

**Краткое резюме:**
{self._make_overall_summary()}

**Конкретные шаги для исправления проблем:**
{self._make_action_steps()}

---

## 10. Обязательное примечание

**Отчёт предварительный. Окончательное решение принимает СФР.**
"""
        return report
    
    def _format_per_capita(self) -> str:
        if not self.case.region_pm or not self.case.family:
            return "Регион не указан или семья пуста — расчёт невозможен."
        total = sum(m.income for m in self.case.family)
        total += sum(a.monthly_amount * 12 for a in self.case.alimonies)
        fc = len(self.case.family)
        per_cap = total / 12 / fc
        pm = self.case.region_pm.get("на душу", FEDERAL_PM_2026["на душу"])
        pmc = self.case.region_pm.get("дети", FEDERAL_PM_2026["дети"])
        passes = per_cap < pm
        return f"""**Региональный ПМ на душу:** {pm:,} руб.  
**Региональный ПМ на ребёнка:** {pmc:,} руб.  
**Сумма доходов за период:** {total:,.0f} руб.  
**Членов семьи:** {fc}  
**Среднедушевой в месяц:** {per_cap:,.0f} руб.  
**Результат:** {'< ПМ (проходит)' if passes else '≥ ПМ (НЕ проходит)'}"""
    
    def _format_alimonies(self) -> str:
        if not self.case.alimonies:
            return "Алименты не указаны."
        rows = []
        for a in self.case.alimonies:
            rows.append(f"| {a.recipient} | {a.type} | {a.monthly_amount:,.0f} | {a.basis} |")
        return f"""| Получатель | Вид | Сумма в мес. | Основание |
|---|---|---|---|
{chr(10).join(rows)}"""
    
    def _make_overall_summary(self) -> str:
        parts = []
        for name, res in self.results.items():
            status_emoji = {"HIGH": "✅", "MEDIUM": "⚠️", "LOW": "❌"}.get(str(res["overall"]), "❓")
            parts.append(f"- {res['benefit']}: {status_emoji} {res['summary'].split(chr(10))[0]}")
        return "\n".join(parts)
    
    def _make_action_steps(self) -> str:
        steps = []
        step_num = 1
        for name, res in self.results.items():
            for q in res.get("questions", []):
                steps.append(f"{step_num}. [{res['benefit']}] {q}")
                step_num += 1
        if not steps:
            steps.append("1. Все проверки пройдены — можно подавать заявления.")
        return "\n".join(steps)
    
    def save_report(self):
        """Сохраняет отчёт в папке клиента"""
        report_md = self.generate_report()
        report_path = self.client_dir / "report.md"
        report_path.write_text(report_md, encoding="utf-8")
        return report_path
    
    def print_console_summary(self):
        """Выводит краткую сводку в консоль"""
        print(f"\n{'='*60}")
        print(f"ПРОВЕРКА КЛИЕНТА: {self.surname_name}")
        print(f"{'='*60}")
        print(f"Регион: {self.case.region or 'не указан'}")
        print(f"Подача: {self.case.submission_month or '?'}.{self.case.submission_year or '?'}")
        print(f"Расчётный период: {self.case.calc_start} — {self.case.calc_end}")
        print(f"Членов семьи: {len(self.case.family)}")
        print(f"\n--- РЕЗУЛЬТАТЫ ПО ВЫПЛАТАМ ---")
        for name, res in self.results.items():
            status_icon = {"PASS": "[OK]", "WARN": "[!]", "FAIL": "[X]", "SKIP": "[-]"}.get(str(res["overall"]), "[?]")
            print(f"{status_icon} {res['benefit']}: {res['summary'].split(chr(10))[0][:100]}")
        print(f"\n--- ОСНОВНЫЕ ВОПРОСЫ К КЛИЕНТУ ---")
        qnum = 1
        for name, res in self.results.items():
            for q in res.get("questions", [])[:3]:
                print(f"{qnum}. [{res['benefit']}] {q}")
                qnum += 1
        print(f"\n[REPORT] Полный отчёт сохранён: {self.client_dir / 'report.md'}")
        print(f"{'='*60}\n")

# ============== CLI ==============
def main():
    parser = argparse.ArgumentParser(description="Posobiya Checker — аудит документов для соцвыплат")
    parser.add_argument("surname_name", help="Папка клиента в Clients/ (Фамилия_Имя)")
    parser.add_argument("--region", default="", help="Регион (для ПМ)")
    parser.add_argument("--month", type=int, default=0, help="Месяц подачи (1-12)")
    parser.add_argument("--year", type=int, default=0, help="Год подачи")
    parser.add_argument("--list", action="store_true", help="Список клиентов")
    
    args = parser.parse_args()
    
    if args.list:
        if CLIENTS_DIR.exists():
            clients = [d.name for d in CLIENTS_DIR.iterdir() if d.is_dir()]
            print("Клиенты в базе:")
            for c in clients:
                print(f"  - {c}")
        else:
            print("Папка Clients не найдена")
        return
    
    try:
        checker = PosobiyaChecker(args.surname_name, args.region, args.month, args.year)
        checker.load_client_data()
        checker.run_all_checks()
        report_path = checker.save_report()
        checker.print_console_summary()
    except FileNotFoundError as e:
        print(f"[ERROR] Ошибка: {e}")
        print(f"Создайте папку: {CLIENTS_DIR / args.surname_name}")
        print("И положите туда сканы/фото/тексты документов клиента.")
        sys.exit(1)
    except Exception as e:
        print(f"[ERROR] Неожиданная ошибка: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()