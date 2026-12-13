#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Posobiya Mobile App — Flet (Material Design) для Android
Модульная архитектура: легко добавлять новые выплаты, экраны, проверки
"""

import flet as ft
import os
import sys
import json
import asyncio
from pathlib import Path
from datetime import date, datetime
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
import importlib.util

# ============== КОНФИГУРАЦИЯ ПУТЕЙ ==============
def get_base_dir() -> Path:
    """Определяет базовую папку (работает и в Flet, и при запуске напрямую)"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    return Path(__file__).parent

BASE_DIR = get_base_dir()
DATA_DIR = BASE_DIR / "data"
CLIENTS_DIR = DATA_DIR / "Clients"
CHECKLISTS_DIR = BASE_DIR / "_Checklists"
TEMPLATES_DIR = BASE_DIR / "_Templates"

# Создаём папки при старте
for d in (DATA_DIR, CLIENTS_DIR, CHECKLISTS_DIR, TEMPLATES_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ============== ДОБАВЛЯЕМ ПУТЬ К СТАРОМУ ЧЕКЕРУ ==============
sys.path.insert(0, str(BASE_DIR))

# ============== МОДЕЛИ ДАННЫХ ==============
class BenefitType(Enum):
    EDINOE_POSOBIE = "Единое пособие на детей"
    BIR = "Пособие по беременности и родам"
    ONETIME_BIRTH = "Единовременное при рождении"
    CHILDCARE_1_5 = "Пособие по уходу до 1.5 лет"
    MATCAP_MONTHLY = "Ежемесячная выплата из маткапитала"
    MATCAP_CERT = "Материнский капитал (сертификат)"

class CheckStatus(Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"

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
    type: str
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
    document_files: List[str] = field(default_factory=list)  # пути к файлам

    def to_dict(self) -> dict:
        return {
            "surname_name": self.surname_name,
            "region": self.region,
            "region_pm": self.region_pm,
            "submission_month": self.submission_month,
            "submission_year": self.submission_year,
            "calc_start": self.calc_start,
            "calc_end": self.calc_end,
            "family": [asdict(m) for m in self.family],
            "properties": [asdict(p) for p in self.properties],
            "alimonies": [asdict(a) for a in self.alimonies],
            "documents_present": self.documents_present,
            "missing_docs": self.missing_docs,
            "document_files": self.document_files,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ClientCase":
        case = cls(
            surname_name=data.get("surname_name", ""),
            region=data.get("region", ""),
            region_pm=data.get("region_pm", {}),
            submission_month=data.get("submission_month", 0),
            submission_year=data.get("submission_year", 0),
            calc_start=data.get("calc_start", ""),
            calc_end=data.get("calc_end", ""),
            family=[FamilyMember(**m) for m in data.get("family", [])],
            properties=[PropertyItem(**p) for p in data.get("properties", [])],
            alimonies=[Alimony(**a) for a in data.get("alimonies", [])],
            documents_present=data.get("documents_present", {}),
            missing_docs=data.get("missing_docs", []),
            document_files=data.get("document_files", []),
        )
        return case

# ============== БАЗОВЫЙ КЛАСС ПРОВЕРЩИКА (ПЛАГИН) ==============
class BaseChecker:
    """Базовый класс для проверок выплат. Наследуйте для добавления новых типов."""
    
    benefit_type: BenefitType
    display_name: str
    icon: str = ft.Icons.CHECK_CIRCLE
    color: str = ft.Colors.BLUE
    
    def __init__(self, case: ClientCase):
        self.case = case
    
    async def check(self) -> Dict[str, Any]:
        """Возвращает dict с результатами проверки"""
        raise NotImplementedError
    
    def get_summary_card(self, result: Dict[str, Any]) -> ft.Control:
        """Карточка результата для списка проверок"""
        status = result.get("overall", CheckStatus.SKIP)
        status_colors = {
            CheckStatus.PASS: ft.Colors.GREEN,
            CheckStatus.WARN: ft.Colors.ORANGE,
            CheckStatus.FAIL: ft.Colors.RED,
            CheckStatus.SKIP: ft.Colors.GREY,
        }
        status_icons = {
            CheckStatus.PASS: ft.Icons.CHECK_CIRCLE,
            CheckStatus.WARN: ft.Icons.WARNING,
            CheckStatus.FAIL: ft.Icons.CANCEL,
            CheckStatus.SKIP: ft.Icons.HELP_OUTLINE,
        }
        return ft.Card(
            content=ft.Container(
                content=ft.Row([
                    ft.Icon(status_icons.get(status, ft.Icons.HELP), 
                           color=status_colors.get(status, ft.Colors.GREY), size=28),
                    ft.Column([
                        ft.Text(self.display_name, weight=ft.FontWeight.BOLD, size=16),
                        ft.Text(result.get("summary", "").split("\n")[0][:80], 
                               size=12, color=ft.Colors.GREY_600),
                    ], expand=True),
                    ft.IconButton(ft.Icons.CHEVRON_RIGHT, on_click=lambda _: self.show_details(result)),
                ]),
                padding=16,
            ),
            elevation=2,
        )
    
    def show_details(self, result: Dict[str, Any]):
        """Показывает детали (переопределяется в UI)"""
        pass

# ============== РЕЕСТР ПРОВЕРЩИКОВ ==============
CHECKER_REGISTRY: Dict[BenefitType, type] = {}

def register_checker(checker_class: type):
    """Декоратор для регистрации новых проверщиков"""
    CHECKER_REGISTRY[checker_class.benefit_type] = checker_class
    return checker_class

def get_all_checkers(case: ClientCase) -> List[BaseChecker]:
    """Возвращает экземпляры всех зарегистрированных проверщиков"""
    return [cls(case) for cls in CHECKER_REGISTRY.values()]

# ============== СЕРВИСЫ (БИЗНЕС-ЛОГИКА) ==============
class ClientService:
    """Работа с клиентами: сохранение, загрузка, список"""
    
    @staticmethod
    def get_all_clients() -> List[str]:
        if not CLIENTS_DIR.exists():
            return []
        return sorted([d.name for d in CLIENTS_DIR.iterdir() if d.is_dir()])
    
    @staticmethod
    def load_client(surname_name: str) -> Optional[ClientCase]:
        meta_file = CLIENTS_DIR / surname_name / "meta.json"
        if meta_file.exists():
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            return ClientCase.from_dict(data)
        return None
    
    @staticmethod
    def save_client(case: ClientCase):
        client_dir = CLIENTS_DIR / case.surname_name
        client_dir.mkdir(parents=True, exist_ok=True)
        meta_file = client_dir / "meta.json"
        meta_file.write_text(json.dumps(case.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    
    @staticmethod
    def delete_client(surname_name: str):
        import shutil
        client_dir = CLIENTS_DIR / surname_name
        if client_dir.exists():
            shutil.rmtree(client_dir)
    
    @staticmethod
    def create_client(surname_name: str, region: str = "", month: int = 0, year: int = 0) -> ClientCase:
        case = ClientCase(
            surname_name=surname_name,
            region=region,
            submission_month=month,
            submission_year=year,
        )
        ClientService.save_client(case)
        return case

class DocumentService:
    """Работа с документами: сохранение файлов, OCR, парсинг"""
    
    SUPPORTED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp", ".txt", ".md", ".csv"}
    
    @staticmethod
    def get_client_files(surname_name: str) -> List[Path]:
        client_dir = CLIENTS_DIR / surname_name
        if not client_dir.exists():
            return []
        return [f for f in client_dir.iterdir() if f.is_file() and f.suffix.lower() in DocumentService.SUPPORTED_EXT]
    
    @staticmethod
    async def save_uploaded_file(surname_name: str, file_data: bytes, filename: str) -> Path:
        client_dir = CLIENTS_DIR / surname_name
        client_dir.mkdir(parents=True, exist_ok=True)
        dest = client_dir / filename
        dest.write_bytes(file_data)
        return dest
    
    @staticmethod
    def read_text_file(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return ""
    
    @staticmethod
    def extract_text_from_pdf(path: Path) -> str:
        text = ""
        try:
            import fitz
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
    
    @staticmethod
    def extract_text_from_image(path: Path) -> str:
        try:
            import pytesseract
            from PIL import Image
            img = Image.open(path)
            return pytesseract.image_to_string(img, lang="rus+eng")
        except ImportError:
            return ""
        except Exception:
            return ""
    
    @staticmethod
    def read_any_file(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".txt", ".md", ".json", ".csv", ".html", ".htm"}:
            return DocumentService.read_text_file(path)
        elif suffix == ".pdf":
            return DocumentService.extract_text_from_pdf(path)
        elif suffix in {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}:
            return DocumentService.extract_text_from_image(path)
        else:
            return DocumentService.read_text_file(path)

class CheckerService:
    """Оркестратор проверок"""
    
    def __init__(self, case: ClientCase):
        self.case = case
        self.checkers = get_all_checkers(case)
    
    async def run_all_checks(self, progress_callback: Optional[Callable[[str, float], None]] = None) -> Dict[str, Dict]:
        results = {}
        total = len(self.checkers)
        for i, checker in enumerate(self.checkers):
            if progress_callback:
                progress_callback(f"Проверка: {checker.display_name}", (i / total) * 100)
            try:
                results[checker.benefit_type.value] = await checker.check()
            except Exception as e:
                results[checker.benefit_type.value] = {
                    "benefit": checker.display_name,
                    "checks": {},
                    "overall": CheckStatus.FAIL,
                    "summary": f"Ошибка проверки: {e}",
                    "questions": []
                }
        if progress_callback:
            progress_callback("Готово", 100)
        return results

# ============== ИМПОРТ СТАРЫХ ПРОВЕРЩИКОВ (АДАПТЕРЫ) ==============
# Подключаем логику из posobiya_checker.py через динамический импорт
def load_legacy_checkers():
    """Загружает проверщики из posobiya_checker.py и адаптирует под новый интерфейс"""
    try:
        spec = importlib.util.spec_from_file_location("legacy", BASE_DIR / "posobiya_checker.py")
        legacy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(legacy)
        
        # Адаптеры для каждого типа проверки
        @register_checker
        class EdinoePosobieAdapter(BaseChecker):
            benefit_type = BenefitType.EDINOE_POSOBIE
            display_name = "Единое пособие на детей"
            icon = ft.Icons.CHILD_CARE
            color = ft.Colors.BLUE
            
            async def check(self) -> Dict[str, Any]:
                checker = legacy.EdinoePosobieChecker(self.case)
                result = checker.check()
                # Нормализуем статус
                status_map = {
                    legacy.CheckStatus.PASS: CheckStatus.PASS,
                    legacy.CheckStatus.WARN: CheckStatus.WARN,
                    legacy.CheckStatus.FAIL: CheckStatus.FAIL,
                    legacy.CheckStatus.SKIP: CheckStatus.SKIP,
                }
                result["overall"] = status_map.get(result.get("overall", legacy.CheckStatus.FAIL), CheckStatus.FAIL)
                return result
        
        @register_checker
        class BirAdapter(BaseChecker):
            benefit_type = BenefitType.BIR
            display_name = "Пособие по беременности и родам"
            icon = ft.Icons.PREGNANT_WOMAN
            color = ft.Colors.PINK
            
            async def check(self) -> Dict[str, Any]:
                checker = legacy.BirChecker(self.case)
                result = checker.check()
                status_map = {
                    legacy.CheckStatus.PASS: CheckStatus.PASS,
                    legacy.CheckStatus.WARN: CheckStatus.WARN,
                    legacy.CheckStatus.FAIL: CheckStatus.FAIL,
                    legacy.CheckStatus.SKIP: CheckStatus.SKIP,
                }
                result["overall"] = status_map.get(result.get("overall", legacy.CheckStatus.FAIL), CheckStatus.FAIL)
                return result
        
        @register_checker
        class OneTimeBirthAdapter(BaseChecker):
            benefit_type = BenefitType.ONETIME_BIRTH
            display_name = "Единовременное при рождении"
            icon = ft.Icons.CELEBRATION
            color = ft.Colors.GREEN
            
            async def check(self) -> Dict[str, Any]:
                checker = legacy.OneTimeBirthChecker(self.case)
                result = checker.check()
                status_map = {
                    legacy.CheckStatus.PASS: CheckStatus.PASS,
                    legacy.CheckStatus.WARN: CheckStatus.WARN,
                    legacy.CheckStatus.FAIL: CheckStatus.FAIL,
                    legacy.CheckStatus.SKIP: CheckStatus.SKIP,
                }
                result["overall"] = status_map.get(result.get("overall", legacy.CheckStatus.FAIL), CheckStatus.FAIL)
                return result
        
        @register_checker
        class MatcapAdapter(BaseChecker):
            benefit_type = BenefitType.MATCAP_CERT
            display_name = "Материнский капитал"
            icon = ft.Icons.ACCOUNT_BALANCE_WALLET
            color = ft.Colors.PURPLE
            
            async def check(self) -> Dict[str, Any]:
                checker = legacy.MatcapChecker(self.case)
                result = checker.check()
                status_map = {
                    legacy.CheckStatus.PASS: CheckStatus.PASS,
                    legacy.CheckStatus.WARN: CheckStatus.WARN,
                    legacy.CheckStatus.FAIL: CheckStatus.FAIL,
                    legacy.CheckStatus.SKIP: CheckStatus.SKIP,
                }
                result["overall"] = status_map.get(result.get("overall", legacy.CheckStatus.FAIL), CheckStatus.FAIL)
                return result
        
        print("✅ Legacy checkers loaded successfully")
    except Exception as e:
        print(f"⚠️ Legacy checkers not loaded: {e}")
        # Fallback: заглушки
        for bt in BenefitType:
            @register_checker
            class FallbackChecker(BaseChecker):
                benefit_type = bt
                display_name = bt.value
                async def check(self): return {"benefit": bt.value, "overall": CheckStatus.SKIP, "summary": "Не загружен", "questions": []}

# Загружаем при импорте модуля
load_legacy_checkers()

# ============== UI КОМПОНЕНТЫ ==============
class AppColors:
    PRIMARY = ft.Colors.BLUE_700
    PRIMARY_CONTAINER = ft.Colors.BLUE_50
    SECONDARY = ft.Colors.TEAL_600
    SURFACE = ft.Colors.WHITE
    BACKGROUND = ft.Colors.GREY_50
    ERROR = ft.Colors.RED_600
    WARNING = ft.Colors.ORANGE_600
    SUCCESS = ft.Colors.GREEN_600
    ON_PRIMARY = ft.Colors.WHITE
    ON_SURFACE = ft.Colors.GREY_900

class Styles:
    @staticmethod
    def card(elevation=2, padding=16):
        return {
            "elevation": elevation,
            "color": AppColors.SURFACE,
            "padding": padding,
            "border_radius": 12,
        }
    
    @staticmethod
    def button_primary():
        return ft.ButtonStyle(
            color=AppColors.ON_PRIMARY,
            bgcolor=AppColors.PRIMARY,
            padding=ft.Padding(24, 12, 24, 12),
            shape=ft.RoundedRectangleBorder(radius=8),
        )
    
    @staticmethod
    def button_secondary():
        return ft.ButtonStyle(
            color=AppColors.PRIMARY,
            bgcolor=AppColors.PRIMARY_CONTAINER,
            padding=ft.Padding(16, 8, 16, 8),
            shape=ft.RoundedRectangleBorder(radius=8),
        )
    
    @staticmethod
    def input_field():
        return {
            "border_radius": 8,
            "filled": True,
            "fill_color": AppColors.SURFACE,
            "border_color": ft.Colors.GREY_300,
            "focused_border_color": AppColors.PRIMARY,
            "content_padding": ft.Padding(16, 12, 16, 12),
        }

# ============== ЭКРАНЫ (VIEWS) ==============
class BaseView:
    """Базовый класс экрана с навигацией"""
    
    def __init__(self, app: "PosobiyaApp"):
        self.app = app
        self.page = app.page
    
    def build(self) -> ft.Control:
        raise NotImplementedError
    
    def show_snack(self, message: str, color: str = AppColors.PRIMARY):
        self.page.snack_bar = ft.SnackBar(
            content=ft.Text(message, color=ft.Colors.WHITE),
            bgcolor=color,
            duration=3000,
        )
        self.page.snack_bar.open = True
        self.page.update()
    
    def show_dialog(self, title: str, content: ft.Control, actions: List[ft.TextButton] = None):
        dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=content,
            actions=actions or [ft.TextButton("OK", on_click=lambda _: self.close_dialog(dlg))],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.dialog = dlg
        dlg.open = True
        self.page.update()
    
    def close_dialog(self, dlg: ft.AlertDialog):
        dlg.open = False
        self.page.update()

class HomeView(BaseView):
    """Главный экран: список клиентов"""
    
    def build(self) -> ft.Control:
        clients = ClientService.get_all_clients()
        
        client_cards = []
        for surname in clients:
            case = ClientService.load_client(surname)
            if not case:
                continue
            
            # Статус последней проверки
            last_check = "Не проверялся"
            if (CLIENTS_DIR / surname / "report.md").exists():
                mtime = datetime.fromtimestamp((CLIENTS_DIR / surname / "report.md").stat().st_mtime)
                last_check = f"Проверен: {mtime.strftime('%d.%m.%Y %H:%M')}"
            
            client_cards.append(
                ft.Card(
                    content=ft.ListTile(
                        leading=ft.CircleAvatar(
                            content=ft.Text(surname[0].upper(), size=20, weight=ft.FontWeight.BOLD),
                            bgcolor=AppColors.PRIMARY_CONTAINER,
                            color=AppColors.PRIMARY,
                        ),
                        title=ft.Text(surname.replace("_", " "), weight=ft.FontWeight.BOLD),
                        subtitle=ft.Column([
                            ft.Text(f"Регион: {case.region or 'не указан'}"),
                            ft.Text(f"Подача: {case.submission_month or '?'}.{case.submission_year or '?'}"),
                            ft.Text(last_check, size=12, color=ft.Colors.GREY_600),
                        ], spacing=2),
                        trailing=ft.PopupMenuButton(
                            icon=ft.Icons.MORE_VERT,
                            items=[
                                ft.PopupMenuItem(text="Проверить", icon=ft.Icons.CHECK_CIRCLE,
                                               on_click=lambda _, s=surname: self.app.navigate_to_check(s)),
                                ft.PopupMenuItem(text="Документы", icon=ft.Icons.FOLDER,
                                               on_click=lambda _, s=surname: self.app.navigate_to_docs(s)),
                                ft.PopupMenuItem(text="Отчёт", icon=ft.Icons.DESCRIPTION,
                                               on_click=lambda _, s=surname: self.app.navigate_to_report(s)),
                                ft.PopupMenuItem(text="Удалить", icon=ft.Icons.DELETE, color=AppColors.ERROR,
                                               on_click=lambda _, s=surname: self.confirm_delete(s)),
                            ],
                        ),
                        on_tap=lambda _, s=surname: self.app.navigate_to_client(s),
                    ),
                    **Styles.card(),
                )
            )
        
        return ft.Column([
            # Header
            ft.Container(
                content=ft.Row([
                    ft.Column([
                        ft.Text("Posobiya", size=28, weight=ft.FontWeight.BOLD, color=AppColors.PRIMARY),
                        ft.Text("Проверка документов для соцвыплат", size=14, color=ft.Colors.GREY_600),
                    ]),
                    ft.IconButton(
                        ft.Icons.SETTINGS,
                        on_click=lambda _: self.app.navigate_to_settings(),
                        tooltip="Настройки",
                    ),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                padding=ft.Padding(16, 16, 16, 8),
            ),
            
            # Список клиентов или пустое состояние
            ft.Expanded(
                child=ft.RefreshIndicator(
                    on_refresh=self.refresh_clients,
                    child=ft.ListView(
                        controls=client_cards if client_cards else [
                            ft.Container(
                                content=ft.Column([
                                    ft.Icon(ft.Icons.PEOPLE_OUTLINE, size=64, color=ft.Colors.GREY_400),
                                    ft.Text("Клиентов пока нет", size=18, weight=ft.FontWeight.W_500, color=ft.Colors.GREY_600),
                                    ft.Text("Нажмите «+» чтобы добавить первого клиента", size=14, color=ft.Colors.GREY_500),
                                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
                                alignment=ft.alignment.center,
                                expand=True,
                            )
                        ],
                        spacing=8,
                        padding=16,
                    ),
                ),
            ),
            
            # FAB
            ft.FloatingActionButton(
                content=ft.Icon(ft.Icons.ADD, size=28),
                on_click=self.add_client,
                bgcolor=AppColors.PRIMARY,
                foreground_color=AppColors.ON_PRIMARY,
                tooltip="Добавить клиента",
            ),
        ], expand=True)
    
    async def refresh_clients(self, e):
        self.app.navigate_home()
    
    def add_client(self, e):
        self.show_add_client_dialog()
    
    def show_add_client_dialog(self):
        surname_field = ft.TextField(label="Фамилия", **Styles.input_field())
        name_field = ft.TextField(label="Имя", **Styles.input_field())
        region_field = ft.TextField(label="Регион (для ПМ)", **Styles.input_field())
        month_field = ft.TextField(label="Месяц подачи (1-12)", keyboard_type=ft.KeyboardType.NUMBER, **Styles.input_field())
        year_field = ft.TextField(label="Год подачи", keyboard_type=ft.KeyboardType.NUMBER, **Styles.input_field())
        
        def on_save(e):
            surname = surname_field.value.strip()
            name = name_field.value.strip()
            if not surname or not name:
                self.show_snack("Введите фамилию и имя", AppColors.ERROR)
                return
            surname_name = f"{surname}_{name}"
            if surname_name in ClientService.get_all_clients():
                self.show_snack("Клиент уже существует", AppColors.WARNING)
                return
            ClientService.create_client(
                surname_name=surname_name,
                region=region_field.value.strip(),
                month=int(month_field.value) if month_field.value else 0,
                year=int(year_field.value) if year_field.value else 0,
            )
            self.close_dialog(dlg)
            self.app.navigate_home()
            self.show_snack(f"Клиент {surname} {name} добавлен")
        
        dlg = ft.AlertDialog(
            title=ft.Text("Новый клиент"),
            content=ft.Column([
                surname_field, name_field, region_field, month_field, year_field,
            ], tight=True, spacing=12),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _: self.close_dialog(dlg)),
                ft.ElevatedButton("Создать", on_click=on_save, style=Styles.button_primary()),
            ],
        )
        self.show_dialog("Новый клиент", dlg.content, dlg.actions)
    
    def confirm_delete(self, surname_name: str):
        def on_confirm(e):
            ClientService.delete_client(surname_name)
            self.close_dialog(dlg)
            self.app.navigate_home()
            self.show_snack("Клиент удалён")
        
        dlg = ft.AlertDialog(
            title=ft.Text("Удалить клиента?"),
            content=ft.Text(f"Клиент {surname_name.replace('_', ' ')} и все его документы будут удалены безвозвратно."),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _: self.close_dialog(dlg)),
                ft.TextButton("Удалить", on_click=on_confirm, style=ft.ButtonStyle(color=AppColors.ERROR)),
            ],
        )
        self.show_dialog("Удалить клиента?", dlg.content, dlg.actions)

class ClientView(BaseView):
    """Карточка клиента: данные, действия"""
    
    def __init__(self, app: "PosobiyaApp", surname_name: str):
        super().__init__(app)
        self.surname_name = surname_name
        self.case = ClientService.load_client(surname_name)
    
    def build(self) -> ft.Control:
        if not self.case:
            return ft.Container(
                content=ft.Text("Клиент не найден", size=18, color=AppColors.ERROR),
                alignment=ft.alignment.center,
                expand=True,
            )
        
        # Кнопки действий
        actions = ft.Row([
            ft.ElevatedButton.icon(
                icon=ft.Icons.UPLOAD_FILE,
                label="Документы",
                on_click=lambda _: self.app.navigate_to_docs(self.surname_name),
                style=Styles.button_secondary(),
            ),
            ft.ElevatedButton.icon(
                icon=ft.Icons.CHECK_CIRCLE,
                label="Проверить",
                on_click=lambda _: self.app.navigate_to_check(self.surname_name),
                style=Styles.button_primary(),
            ),
            ft.ElevatedButton.icon(
                icon=ft.Icons.DESCRIPTION,
                label="Отчёт",
                on_click=lambda _: self.app.navigate_to_report(self.surname_name),
                style=Styles.button_secondary(),
            ),
        ], spacing=12, wrap=True)
        
        # Информация о клиенте
        info_cards = ft.Row([
            ft.Card(
                content=ft.Container(
                    content=ft.Column([
                        ft.Text("Регион", size=12, color=ft.Colors.GREY_600),
                        ft.Text(self.case.region or "не указан", weight=ft.FontWeight.BOLD, size=16),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    padding=16,
                ),
                **Styles.card(),
            ),
            ft.Card(
                content=ft.Container(
                    content=ft.Column([
                        ft.Text("Месяц подачи", size=12, color=ft.Colors.GREY_600),
                        ft.Text(f"{self.case.submission_month or '?'}.{self.case.submission_year or '?'}", weight=ft.FontWeight.BOLD, size=16),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    padding=16,
                ),
                **Styles.card(),
            ),
            ft.Card(
                content=ft.Container(
                    content=ft.Column([
                        ft.Text("Расчётный период", size=12, color=ft.Colors.GREY_600),
                        ft.Text(f"{self.case.calc_start or '?'} — {self.case.calc_end or '?'}", weight=ft.FontWeight.BOLD, size=14),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    padding=16,
                ),
                **Styles.card(),
            ),
            ft.Card(
                content=ft.Container(
                    content=ft.Column([
                        ft.Text("Документов", size=12, color=ft.Colors.GREY_600),
                        ft.Text(str(len(self.case.document_files)), weight=ft.FontWeight.BOLD, size=20),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    padding=16,
                ),
                **Styles.card(),
            ),
        ], spacing=12, wrap=True)
        
        # Семья
        family_rows = []
        for m in self.case.family:
            family_rows.append(
                ft.DataRow(cells=[
                    ft.DataCell(ft.Text(m.fio)),
                    ft.DataCell(ft.Text(m.role)),
                    ft.DataCell(ft.Text(str(m.age))),
                    ft.DataCell(ft.Icon(ft.Icons.CHECK if m.is_able_bodied else ft.Icons.CLOSE, 
                                     color=AppColors.SUCCESS if m.is_able_bodied else ft.Colors.GREY)),
                    ft.DataCell(ft.Text(f"{m.income:,.0f}" if m.income else "—")),
                ])
            )
        
        family_table = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("ФИО")),
                ft.DataColumn(ft.Text("Роль")),
                ft.DataColumn(ft.Text("Возраст")),
                ft.DataColumn(ft.Text("Трудосп.")),
                ft.DataColumn(ft.Text("Доход")),
            ],
            rows=family_rows,
            column_spacing=16,
            horizontal_margin=16,
        )
        
        return ft.ListView(
            controls=[
                # AppBar
                ft.Container(
                    content=ft.Row([
                        ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_home()),
                        ft.Column([
                            ft.Text(self.surname_name.replace("_", " "), size=20, weight=ft.FontWeight.BOLD),
                            ft.Text(f"{len(self.case.family)} чел. в семье", size=12, color=ft.Colors.GREY_600),
                        ], expand=True),
                        ft.PopupMenuButton(
                            icon=ft.Icons.MORE_VERT,
                            items=[
                                ft.PopupMenuItem(text="Редактировать", icon=ft.Icons.EDIT,
                                               on_click=lambda _: self.edit_client()),
                                ft.PopupMenuItem(text="Удалить", icon=ft.Icons.DELETE, color=AppColors.ERROR,
                                               on_click=lambda _: self.confirm_delete()),
                            ],
                        ),
                    ]),
                    padding=ft.Padding(8, 8, 8, 0),
                ),
                
                ft.Container(content=actions, padding=ft.Padding(16, 8, 16, 8)),
                
                ft.Container(
                    content=ft.Text("Информация", size=16, weight=ft.FontWeight.BOLD),
                    padding=ft.Padding(16, 8, 16, 8),
                ),
                ft.Container(content=info_cards, padding=ft.Padding(16, 0, 16, 8)),
                
                ft.Container(
                    content=ft.Text("Состав семьи", size=16, weight=ft.FontWeight.BOLD),
                    padding=ft.Padding(16, 16, 16, 8),
                ),
                ft.Container(
                    content=ft.Column([family_table], scroll=ft.ScrollMode.AUTO),
                    padding=ft.Padding(16, 0, 16, 16),
                ),
            ],
            expand=True,
        )
    
    def edit_client(self):
        # Аналогично add_client, но с заполненными полями
        pass
    
    def confirm_delete(self):
        def on_confirm(e):
            ClientService.delete_client(self.surname_name)
            self.close_dialog(dlg)
            self.app.navigate_home()
            self.show_snack("Клиент удалён")
        
        dlg = ft.AlertDialog(
            title=ft.Text("Удалить клиента?"),
            content=ft.Text("Все данные и документы будут удалены безвозвратно."),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _: self.close_dialog(dlg)),
                ft.TextButton("Удалить", on_click=on_confirm, style=ft.ButtonStyle(color=AppColors.ERROR)),
            ],
        )
        self.show_dialog("Удалить клиента?", dlg.content, dlg.actions)

class DocumentsView(BaseView):
    """Экран документов: загрузка, просмотр, OCR"""
    
    def __init__(self, app: "PosobiyaApp", surname_name: str):
        super().__init__(app)
        self.surname_name = surname_name
        self.case = ClientService.load_client(surname_name)
        self.file_picker = ft.FilePicker(on_result=self.on_files_selected)
        self.page.overlay.append(self.file_picker)
        self.camera_picker = ft.FilePicker(on_result=self.on_camera_result)
        self.page.overlay.append(self.camera_picker)
    
    def build(self) -> ft.Control:
        if not self.case:
            return ft.Text("Клиент не найден", color=AppColors.ERROR)
        
        # Список файлов
        file_items = []
        for fpath in self.case.document_files:
            full_path = CLIENTS_DIR / self.surname_name / fpath
            if full_path.exists():
                file_items.append(self._file_item(full_path))
        
        return ft.Column([
            # AppBar
            ft.Container(
                content=ft.Row([
                    ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_to_client(self.surname_name)),
                    ft.Text("Документы", size=20, weight=ft.FontWeight.BOLD, expand=True),
                    ft.Row([
                        ft.IconButton(ft.Icons.CAMERA_ALT, tooltip="Камера", on_click=self.take_photo),
                        ft.IconButton(ft.Icons.FOLDER_OPEN, tooltip="Выбрать файлы", on_click=self.pick_files),
                    ]),
                ]),
                padding=ft.Padding(8, 8, 8, 0),
            ),
            
            # Список
            ft.Expanded(
                child=ft.ListView(
                    controls=file_items if file_items else [
                        ft.Container(
                            content=ft.Column([
                                ft.Icon(ft.Icons.DESCRIPTION_OUTLINED, size=64, color=ft.Colors.GREY_400),
                                ft.Text("Документов нет", size=18, weight=ft.FontWeight.W_500, color=ft.Colors.GREY_600),
                                ft.Text("Добавьте фото паспорта, СНИЛС, 2-НДФЛ, свидетельства и т.д.", size=14, color=ft.Colors.GREY_500),
                                ft.ElevatedButton.icon(
                                    icon=ft.Icons.ADD_PHOTO_ALTERNATE,
                                    label="Добавить документы",
                                    on_click=self.pick_files,
                                    style=Styles.button_primary(),
                                ),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
                            alignment=ft.alignment.center,
                            expand=True,
                        )
                    ],
                    spacing=8,
                    padding=16,
                ),
            ),
        ], expand=True)
    
    def _file_item(self, path: Path) -> ft.Control:
        suffix = path.suffix.lower()
        icon_map = {
            ".pdf": ft.Icons.PICTURE_AS_PDF,
            ".png": ft.Icons.IMAGE,
            ".jpg": ft.Icons.IMAGE,
            ".jpeg": ft.Icons.IMAGE,
        }
        icon = icon_map.get(suffix, ft.Icons.INSERT_DRIVE_FILE)
        
        return ft.Card(
            content=ft.ListTile(
                leading=ft.Icon(icon, color=AppColors.PRIMARY, size=32),
                title=ft.Text(path.name, weight=ft.FontWeight.W_500),
                subtitle=ft.Text(f"{path.stat().st_size // 1024} KB • {datetime.fromtimestamp(path.stat().st_mtime).strftime('%d.%m.%Y %H:%M')}"),
                trailing=ft.PopupMenuButton(
                    icon=ft.Icons.MORE_VERT,
                    items=[
                        ft.PopupMenuItem(text="Просмотр", icon=ft.Icons.VISIBILITY,
                                       on_click=lambda _, p=path: self.preview_file(p)),
                        ft.PopupMenuItem(text="OCR / Текст", icon=ft.Icons.TEXT_FIELDS,
                                       on_click=lambda _, p=path: self.show_text(p)),
                        ft.PopupMenuItem(text="Удалить", icon=ft.Icons.DELETE, color=AppColors.ERROR,
                                       on_click=lambda _, p=path: self.delete_file(p)),
                    ],
                ),
            ),
            **Styles.card(padding=0),
        )
    
    def pick_files(self, e):
        self.file_picker.pick_files(
            allow_multiple=True,
            allowed_extensions=["pdf", "png", "jpg", "jpeg", "tiff", "bmp", "webp", "txt", "md", "csv"],
        )
    
    def take_photo(self, e):
        # В Flet на Android можно использовать FilePicker с capture
        self.camera_picker.pick_files(
            allow_multiple=True,
            allowed_extensions=["jpg", "jpeg", "png"],
            dialog_title="Сфотографируйте документ",
        )
    
    def on_files_selected(self, e: ft.FilePickerResultEvent):
        if not e.files:
            return
        
        async def save_files():
            for f in e.files:
                # Читаем байты
                file_bytes = f.path.encode() if isinstance(f.path, str) else b""
                # В Flet файл доступен через путь
                import shutil
                dest = CLIENTS_DIR / self.surname_name / f.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f.path, dest)
                
                # Добавляем в метаданные
                if f.name not in self.case.document_files:
                    self.case.document_files.append(f.name)
            
            ClientService.save_client(self.case)
            self.app.navigate_to_docs(self.surname_name)
            self.show_snack(f"Добавлено файлов: {len(e.files)}")
        
        self.page.run_task(save_files)
    
    def on_camera_result(self, e: ft.FilePickerResultEvent):
        self.on_files_selected(e)
    
    def preview_file(self, path: Path):
        # Открываем файл системным просмотрщиком
        import subprocess, sys
        try:
            if sys.platform == "win32":
                os.startfile(path)
            else:
                subprocess.run(["xdg-open", str(path)])
        except Exception as ex:
            self.show_snack(f"Не удалось открыть: {ex}", AppColors.ERROR)
    
    def show_text(self, path: Path):
        text = DocumentService.read_any_file(path)
        dlg = ft.AlertDialog(
            title=ft.Text(path.name),
            content=ft.Container(
                content=ft.Text(text[:3000] or "Текст не извлечён", size=12, selectable=True),
                width=600,
                height=400,
            ),
            actions=[ft.TextButton("Закрыть", on_click=lambda _: self.close_dialog(dlg))],
        )
        self.show_dialog(path.name, dlg.content, dlg.actions)
    
    def delete_file(self, path: Path):
        def on_confirm(e):
            path.unlink(missing_ok=True)
            if path.name in self.case.document_files:
                self.case.document_files.remove(path.name)
            ClientService.save_client(self.case)
            self.close_dialog(dlg)
            self.app.navigate_to_docs(self.surname_name)
            self.show_snack("Файл удалён")
        
        dlg = ft.AlertDialog(
            title=ft.Text("Удалить файл?"),
            content=ft.Text(path.name),
            actions=[
                ft.TextButton("Отмена", on_click=lambda _: self.close_dialog(dlg)),
                ft.TextButton("Удалить", on_click=on_confirm, style=ft.ButtonStyle(color=AppColors.ERROR)),
            ],
        )
        self.show_dialog("Удалить файл?", dlg.content, dlg.actions)

class CheckView(BaseView):
    """Экран проверки: прогресс, результаты"""
    
    def __init__(self, app: "PosobiyaApp", surname_name: str):
        super().__init__(app)
        self.surname_name = surname_name
        self.case = ClientService.load_client(surname_name)
        self.results: Dict[str, Dict] = {}
        self.progress_bar = ft.ProgressBar(visible=False)
        self.progress_text = ft.Text("", size=14, color=ft.Colors.GREY_600)
        self.results_container = ft.Column(spacing=12, scroll=ft.ScrollMode.AUTO)
    
    def build(self) -> ft.Control:
        if not self.case:
            return ft.Text("Клиент не найден", color=AppColors.ERROR)
        
        return ft.Column([
            # AppBar
            ft.Container(
                content=ft.Row([
                    ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_to_client(self.surname_name)),
                    ft.Text("Проверка", size=20, weight=ft.FontWeight.BOLD, expand=True),
                ]),
                padding=ft.Padding(8, 8, 8, 0),
            ),
            
            # Прогресс
            ft.Container(
                content=ft.Column([
                    self.progress_text,
                    self.progress_bar,
                ], spacing=8),
                padding=16,
            ),
            
            # Результаты
            ft.Container(
                content=ft.Text("Результаты проверки", size=16, weight=ft.FontWeight.BOLD),
                padding=ft.Padding(16, 8, 16, 8),
            ),
            ft.Container(
                content=self.results_container,
                padding=ft.Padding(16, 0, 16, 16),
                expand=True,
            ),
            
            # Кнопка запуска
            ft.Container(
                content=ft.ElevatedButton.icon(
                    icon=ft.Icons.PLAY_ARROW,
                    label="Запустить проверку",
                    on_click=self.run_checks,
                    style=Styles.button_primary(),
                    width=float('inf'),
                ),
                padding=16,
            ),
        ], expand=True)
    
    def run_checks(self, e):
        if not self.case.document_files:
            self.show_snack("Сначала добавьте документы", AppColors.WARNING)
            return
        
        # Обновляем расчётный период
        if self.case.submission_month and self.case.submission_year:
            from dateutil.relativedelta import relativedelta
            sub_date = date(self.case.submission_year, self.case.submission_month, 1)
            calc_end = sub_date - relativedelta(months=1)
            calc_start = calc_end - relativedelta(months=11)
            self.case.calc_start = calc_start.strftime("%m.%Y")
            self.case.calc_end = calc_end.strftime("%m.%Y")
        
        # Парсим документы (быстро, синхронно)
        self.parse_documents()
        
        # Запускаем проверки асинхронно
        self.progress_bar.visible = True
        self.progress_bar.value = 0
        self.results_container.controls.clear()
        self.page.update()
        
        async def run():
            service = CheckerService(self.case)
            self.results = await service.run_all_checks(self.on_progress)
            self.show_results()
        
        self.page.run_task(run)
    
    def parse_documents(self):
        """Быстрый парсинг всех документов клиента"""
        all_text = ""
        for fname in self.case.document_files:
            fpath = CLIENTS_DIR / self.surname_name / fname
            if fpath.exists():
                text = DocumentService.read_any_file(fpath)
                if text:
                    self.case.raw_texts[fname] = text
                    all_text += f"\n--- {fname} ---\n{text}"
        
        # Простое извлечение сущностей (можно расширить)
        self._extract_entities(all_text)
    
    def _extract_entities(self, text: str):
        import re
        # ФИО + даты рождения
        patterns = [
            re.compile(r"(?:Фамилия|Фамилия\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Имя|Имя\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Отчество|Отчество\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Дата рождения|Дата\s*рождения\s*[:：])\s*(\d{1,2}[./]\d{1,2}[./]\d{4})", re.IGNORECASE),
            re.compile(r"(?:Реб[её]нок|Ребенок)\s*[\n\r]+(?:Фамилия|Фамилия\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Имя|Имя\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Отчество|Отчество\s*[:：])\s*([А-ЯЁ][а-яё]+)\s*[\n\r]+(?:Дата рождения|Дата\s*рождения\s*[:：])\s*(\d{1,2}[./]\d{1,2}[./]\d{4})", re.IGNORECASE),
        ]
        
        found = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                surname, name, patronymic, birth_str = match.groups()
                fio = f"{surname} {name} {patronymic}"
                try:
                    birth_date = datetime.strptime(birth_str.replace("/", "."), "%d.%m.%Y").date()
                    age = (date.today() - birth_date).days // 365
                except Exception:
                    age = 0
                found.append({"fio": fio, "age": age})
        
        # Дедупликация и создание семьи
        seen = set()
        self.case.family.clear()
        for item in found:
            key = item["fio"].lower()
            if key not in seen:
                seen.add(key)
                role = "заявитель" if not self.case.family else ("супруг" if len(self.case.family) == 1 else "ребёнок")
                is_able = item["age"] >= 18 and item["age"] < 60
                self.case.family.append(FamilyMember(
                    fio=item["fio"], role=role, age=item["age"], is_able_bodied=is_able
                ))
        
        # Доходы (ищем "ИТОГО за YYYY год: NNN NNN руб.")
        import re
        income_pattern = re.compile(r"ИТОГО за (\d{4}) год[:：]?\s*([\d\s]+)\s*руб")
        for match in income_pattern.finditer(text):
            year, amount_str = match.groups()
            amount = float(amount_str.replace(" ", ""))
            # Назначаем первому трудоспособному
            for m in self.case.family:
                if m.is_able_bodied and m.income == 0:
                    m.income = amount
                    m.income_doc = f"2-НДФЛ за {year} год"
                    break
        
        # Документы - определяем по именам файлов
        for fname in self.case.document_files:
            fl = fname.lower()
            if "паспорт" in fl or "passport" in fl:
                self.case.documents_present["passport"] = True
            elif "снилс" in fl or "snils" in fl:
                self.case.documents_present["snils"] = True
            elif "рожден" in fl or "birth" in fl:
                self.case.documents_present["birth_certs"] = True
            elif "брак" in fl or "развод" in fl or "marriage" in fl:
                self.case.documents_present["marriage"] = True
            elif "карта" in fl or "mir" in fl or "реквизит" in fl:
                self.case.documents_present["card_mir"] = True
            elif "2-ндфл" in fl or "ндфл" in fl or "income" in fl or "доход" in fl:
                self.case.documents_present["income_proofs"] = True
                self.case.documents_present["income_2years"] = True
            elif "учеб" in fl or "student" in fl or "справка" in fl:
                self.case.documents_present["student_certs"] = True
            elif "алимент" in fl or "исполн" in fl:
                self.case.documents_present["alimony_docs"] = True
            elif "элен" in fl or "eln" in fl or "больнич" in fl:
                self.case.documents_present["eln_bir"] = True
        
        ClientService.save_client(self.case)
    
    def on_progress(self, message: str, percent: float):
        self.progress_text.value = message
        self.progress_bar.value = percent / 100
        self.page.update()
    
    def show_results(self):
        self.progress_bar.visible = False
        self.progress_text.value = "Проверка завершена"
        self.results_container.controls.clear()
        
        for benefit_name, result in self.results.items():
            checker = next((c for c in get_all_checkers(self.case) if c.benefit_type.value == benefit_name), None)
            if checker:
                self.results_container.controls.append(checker.get_summary_card(result))
            else:
                # Fallback карточка
                self.results_container.controls.append(self._fallback_card(result))
        
        # Кнопка отчёта
        self.results_container.controls.append(
                ft.Container(
                    content=ft.ElevatedButton.icon(
                        icon=ft.Icons.DESCRIPTION,
                        label="Открыть полный отчёт",
                        on_click=lambda _: self.app.navigate_to_report(self.surname_name),
                        style=Styles.button_primary(),
                        width=float('inf'),
                    ),
                    padding=ft.Padding(0, 16, 0, 0),
                )
        )
        
        self.page.update()
    
    def _fallback_card(self, result: Dict) -> ft.Control:
        status = result.get("overall", CheckStatus.SKIP)
        colors = {CheckStatus.PASS: AppColors.SUCCESS, CheckStatus.WARN: AppColors.WARNING, CheckStatus.FAIL: AppColors.ERROR}
        icons = {CheckStatus.PASS: ft.Icons.CHECK_CIRCLE, CheckStatus.WARN: ft.Icons.WARNING, CheckStatus.FAIL: ft.Icons.CANCEL}
        return ft.Card(
            content=ft.Container(
                content=ft.Row([
                    ft.Icon(icons.get(status, ft.Icons.HELP), color=colors.get(status, ft.Colors.GREY), size=28),
                    ft.Column([
                        ft.Text(result.get("benefit", "Проверка"), weight=ft.FontWeight.BOLD),
                        ft.Text(result.get("summary", "").split("\n")[0][:80], size=12, color=ft.Colors.GREY_600),
                    ], expand=True),
                ], padding=16),
            ),
            **Styles.card(),
        )

class ReportView(BaseView):
    """Экран отчёта: красивое отображение report.md"""
    
    def __init__(self, app: "PosobiyaApp", surname_name: str):
        super().__init__(app)
        self.surname_name = surname_name
        self.report_path = CLIENTS_DIR / surname_name / "report.md"
    
    def build(self) -> ft.Control:
        if not self.report_path.exists():
            return ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_to_client(self.surname_name)),
                        ft.Text("Отчёт", size=20, weight=ft.FontWeight.BOLD),
                    ]),
                    padding=ft.Padding(8, 8, 8, 0),
                ),
                ft.Container(
                    content=ft.Column([
                        ft.Icon(ft.Icons.DESCRIPTION_OUTLINED, size=64, color=ft.Colors.GREY_400),
                        ft.Text("Отчёт не найден", size=18, weight=ft.FontWeight.W_500, color=ft.Colors.GREY_600),
                        ft.Text("Сначала запустите проверку", size=14, color=ft.Colors.GREY_500),
                        ft.ElevatedButton.icon(
                            icon=ft.Icons.CHECK_CIRCLE,
                            label="Проверить",
                            on_click=lambda _: self.app.navigate_to_check(self.surname_name),
                            style=Styles.button_primary(),
                        ),
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12),
                    alignment=ft.alignment.center,
                    expand=True,
                ),
            ], expand=True)
        
        content = self.report_path.read_text(encoding="utf-8")
        
        # Простой рендеринг Markdown (Flet поддерживает базовый MD)
        return ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_to_client(self.surname_name)),
                    ft.Text("Отчёт", size=20, weight=ft.FontWeight.BOLD, expand=True),
                    ft.Row([
                        ft.IconButton(ft.Icons.SHARE, tooltip="Поделиться", on_click=self.share_report),
                        ft.IconButton(ft.Icons.DOWNLOAD, tooltip="Сохранить .md", on_click=self.save_report),
                    ]),
                ]),
                padding=ft.Padding(8, 8, 8, 0),
            ),
            ft.Expanded(
                child=ft.Container(
                    content=ft.Markdown(
                        content,
                        selectable=True,
                        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                        code_theme=ft.MarkdownCodeTheme.GITHUB_DARK,
                    ),
                    padding=16,
                ),
            ),
        ], expand=True)
    
    def share_report(self, e):
        # В Flet на Android можно использовать share
        self.show_snack("Функция поделиться в разработке")
    
    def save_report(self, e):
        # Сохранить копию в Downloads
        import shutil
        try:
            dest = Path.home() / "Downloads" / f"report_{self.surname_name}_{date.today().strftime('%Y%m%d')}.md"
            shutil.copy2(self.report_path, dest)
            self.show_snack(f"Отчёт сохранён: {dest.name}")
        except Exception as ex:
            self.show_snack(f"Ошибка: {ex}", AppColors.ERROR)

class ReferenceView(BaseView):
    """Справочник выплат (офлайн)"""
    
    def build(self) -> ft.Control:
        ref_path = CHECKLISTS_DIR / "ALL_BENEFITS_REFERENCE.md"
        
        if ref_path.exists():
            content = ref_path.read_text(encoding="utf-8")
        else:
            content = "# Справочник не найден\n\nФайл `_Checklists/ALL_BENEFITS_REFERENCE.md` отсутствует."
        
        return ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_home()),
                    ft.Text("Справочник выплат", size=20, weight=ft.FontWeight.BOLD),
                ]),
                padding=ft.Padding(8, 8, 8, 0),
            ),
            ft.Expanded(
                child=ft.Container(
                    content=ft.Markdown(
                        content,
                        selectable=True,
                        extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    ),
                    padding=16,
                ),
            ),
        ], expand=True)

class SettingsView(BaseView):
    """Настройки приложения"""
    
    def build(self) -> ft.Control:
        return ft.Column([
            ft.Container(
                content=ft.Row([
                    ft.IconButton(ft.Icons.ARROW_BACK, on_click=lambda _: self.app.navigate_home()),
                    ft.Text("Настройки", size=20, weight=ft.FontWeight.BOLD),
                ]),
                padding=ft.Padding(8, 8, 8, 0),
            ),
            ft.ListView(
                controls=[
                    ft.Card(
                        content=ft.Container(
                            content=ft.Column([
                                ft.ListTile(
                                    leading=ft.Icon(ft.Icons.FOLDER, color=AppColors.PRIMARY),
                                    title=ft.Text("Папка данных"),
                                    subtitle=ft.Text(str(DATA_DIR)),
                                    trailing=ft.IconButton(ft.Icons.COPY, tooltip="Копировать путь",
                                                          on_click=lambda _: self.copy_to_clipboard(str(DATA_DIR))),
                                ),
                                ft.Divider(height=1),
                                ft.ListTile(
                                    leading=ft.Icon(ft.Icons.REFRESH, color=AppColors.PRIMARY),
                                    title=ft.Text("Обновить справочники"),
                                    subtitle=ft.Text("Перезагрузить чек-листы из _Checklists/"),
                                    trailing=ft.ElevatedButton("Обновить", on_click=self.reload_checklists, style=Styles.button_secondary()),
                                ),
                                ft.Divider(height=1),
                                ft.ListTile(
                                    leading=ft.Icon(ft.Icons.INFO, color=AppColors.PRIMARY),
                                    title=ft.Text("О приложении"),
                                    subtitle=ft.Text("Posobiya Mobile v1.0\nЛокальный аудит документов для соцвыплат\nРаботает офлайн, данные не уходят в сеть"),
                                ),
                            ], spacing=0),
                            padding=16,
                        ),
                        **Styles.card(),
                    ),
                ],
                padding=16,
                spacing=12,
            ),
        ], expand=True)
    
    def copy_to_clipboard(self, text: str):
        self.page.set_clipboard(text)
        self.show_snack("Путь скопирован в буфер обмена")
    
    def reload_checklists(self, e):
        load_legacy_checkers()
        self.show_snack("Чек-листы перезагружены")

# ============== ГЛАВНЫЙ КЛАСС ПРИЛОЖЕНИЯ ==============
class PosobiyaApp:
    """Главный класс приложения с навигацией"""
    
    def __init__(self, page: ft.Page):
        self.page = page
        self.current_view: Optional[BaseView] = None
        self.setup_page()
        self.navigate_home()
    
    def setup_page(self):
        self.page.title = "Posobiya"
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.theme = ft.Theme(
            color_scheme_seed=AppColors.PRIMARY,
            use_material3=True,
        )
        self.page.window_width = 400
        self.page.window_height = 800
        self.page.padding = 0
        self.page.bgcolor = AppColors.BACKGROUND
    
    def navigate(self, view: BaseView):
        """Переключает на новый вид"""
        self.current_view = view
        self.page.clean()
        self.page.add(view.build())
        self.page.update()
    
    def navigate_home(self):
        self.navigate(HomeView(self))
    
    def navigate_to_client(self, surname_name: str):
        self.navigate(ClientView(self, surname_name))
    
    def navigate_to_docs(self, surname_name: str):
        self.navigate(DocumentsView(self, surname_name))
    
    def navigate_to_check(self, surname_name: str):
        self.navigate(CheckView(self, surname_name))
    
    def navigate_to_report(self, surname_name: str):
        self.navigate(ReportView(self, surname_name))
    
    def navigate_to_reference(self):
        self.navigate(ReferenceView(self))
    
    def navigate_to_settings(self):
        self.navigate(SettingsView(self))

# ============== ENTRY POINT ==============
def main(page: ft.Page):
    PosobiyaApp(page)

if __name__ == "__main__":
    ft.app(target=main, assets_dir="assets", view=ft.AppView.FLET_APP)