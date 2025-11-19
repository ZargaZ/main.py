# -*- coding: utf-8 -*-
"""
СИСТЕМА УПРАВЛЕНИЯ ДОГОВОРАМИ v3.5
Улучшенная логика согласования с параллельными и последовательными этапами
ООО «Фастлэнд» | Москва, 2025
"""

import os
import re
import sqlite3
import hashlib
import json
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from datetime import datetime, timedelta
from typing import Optional, List, Tuple
import threading
import time
import subprocess
import platform

import tkinter.font as tkfont


class HoverTooltip:
    """Toplevel tooltip with delay."""

    def __init__(self, parent, wraplength=700, delay=500):
        self.parent = parent
        self.wraplength = wraplength
        self.delay = delay
        self._after_id = None
        self._tw = None

    def schedule(self, text, x, y):
        self.cancel()
        self._after_id = self.parent.after(self.delay, lambda: self._show_now(text, x, y))

    def cancel(self):
        if self._after_id:
            try:
                self.parent.after_cancel(self._after_id)
            except Exception:
                pass
        self._after_id = None
        self.hide()

    def _show_now(self, text, x, y):
        self.hide()
        try:
            tw = tk.Toplevel(self.parent)
            tw.wm_overrideredirect(True)
            try:
                tw.attributes("-topmost", True)
            except Exception:
                pass
            lbl = tk.Label(tw, text=text, justify="left", anchor="w",
                           relief="solid", borderwidth=1, padx=6, pady=4,
                           wraplength=self.wraplength)
            lbl.pack()
            tw.update_idletasks()
            sw = tw.winfo_screenwidth()
            sh = tw.winfo_screenheight()
            w = tw.winfo_width()
            h = tw.winfo_height()
            x0 = x + 16
            y0 = y + 16
            if x0 + w > sw:
                x0 = max(sw - w - 10, 10)
            if y0 + h > sh:
                y0 = max(sh - h - 10, 10)
            tw.wm_geometry(f"+{x0}+{y0}")
            self._tw = tw
        except Exception:
            self._tw = None

    def hide(self):
        if self._tw:
            try:
                self._tw.destroy()
            except Exception:
                pass
        self._tw = None


# ======================= КОНФИГУРАЦИЯ =======================
DB_FILE = "fastland_contracts.db"
LOG_FILE = "app_log.txt"
BACKUP_DIR = "backups"


# ======================= УТИЛИТАРНЫЕ ФУНКЦИИ =======================
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()


def format_amount(amount) -> str:
    try:
        if amount is None:
            return "0,00"
        return f"{float(amount):,.2f}".replace(",", " ").replace(".", ",")
    except:
        return "0,00"


def parse_amount(text: str) -> float:
    try:
        return float(text.replace(" ", "").replace(",", "."))
    except:
        return 0.0


def center_window(win):
    """Центрирует окно на экране без фиксированного размера"""
    win.update_idletasks()
    width = win.winfo_reqwidth()
    height = win.winfo_reqheight()
    x = (win.winfo_screenwidth() // 2) - (width // 2)
    y = (win.winfo_screenheight() // 2) - (height // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


def center_window_with_size(win, width, height):
    """Центрирует окно с указанным размером"""
    win.update_idletasks()
    x = (win.winfo_screenwidth() // 2) - (width // 2)
    y = (win.winfo_screenheight() // 2) - (height // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


def log_message(message: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_entry = f"[{timestamp}] {message}\n"
    print(log_entry)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(log_entry)
    except:
        pass


def open_file(file_path: str):
    """Открывает файл с помощью системного приложения по умолчанию"""
    try:
        if os.path.exists(file_path):
            if platform.system() == "Windows":
                os.startfile(file_path)
            elif platform.system() == "Darwin":
                subprocess.run(["open", file_path])
            else:
                subprocess.run(["xdg-open", file_path])
            return True
        else:
            messagebox.showerror("Ошибка", f"Файл не найден:\n{file_path}")
            return False
    except Exception as e:
        messagebox.showerror("Ошибка", f"Не удалось открыть файл:\n{str(e)}")
        return False


class AmountEntry(ttk.Entry):
    def __init__(self, master=None, **kw):
        super().__init__(master, **kw)
        self.bind('<KeyRelease>', self._format)
        self.bind('<FocusOut>', self._format)

    def _format(self, event=None):
        value = self.get()
        cleaned = re.sub(r'[^\d,.]', '', value).replace('.', ',')
        parts = cleaned.split(',')
        if len(parts) > 2:
            cleaned = parts[0] + ',' + ''.join(parts[1:])
        if ',' in cleaned:
            integer, decimal = cleaned.split(',', 1)
            decimal = decimal[:2]
            integer = integer.lstrip('0') or '0'
            if integer != '0':
                integer = f"{int(integer):,}".replace(',', ' ')
            formatted = f"{integer},{decimal}"
        else:
            integer = cleaned.lstrip('0') or '0'
            if integer != '0':
                integer = f"{int(integer):,}".replace(',', ' ')
            formatted = integer
        if formatted != value:
            pos = self.index(tk.INSERT)
            self.delete(0, tk.END)
            self.insert(0, formatted)
            self.icursor(min(pos, len(formatted)))


# ======================= СЕРВИС АВТОМАТИЧЕСКОГО НАЗНАЧЕНИЯ =======================
class AutoAssignService:
    def __init__(self):
        self.user_assignments = {}
        log_message("Сервис автоматического назначения инициализирован")

    def get_next_user_by_round_robin(self, role_name: str) -> Optional[int]:
        """Получить следующего пользователя по принципу round-robin"""
        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute('''
                SELECT u.id FROM users u
                JOIN user_roles ur ON u.id = ur.user_id
                JOIN roles r ON ur.role_id = r.id
                WHERE r.name = ? AND u.is_active = 1
                ORDER BY u.id
            ''', (role_name,))
            users = [row[0] for row in cur.fetchall()]

            if not users:
                return None

            if role_name not in self.user_assignments:
                self.user_assignments[role_name] = 0

            user_id = users[self.user_assignments[role_name] % len(users)]
            self.user_assignments[role_name] += 1

            return user_id
        except Exception as e:
            log_message(f"Ошибка в round-robin назначении: {e}")
            return None


# ======================= ИНИЦИАЛИЗАЦИЯ БД =======================
def init_database():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()

    # Создание таблиц
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS organizations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            inn TEXT, kpp TEXT, ogrn TEXT,
            legal_address TEXT, phone TEXT, email TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            password TEXT NOT NULL,
            department TEXT,
            position TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS user_roles (
            user_id INTEGER,
            role_id INTEGER,
            PRIMARY KEY(user_id, role_id),
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(role_id) REFERENCES roles(id)
        );

        CREATE TABLE IF NOT EXISTS contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contract_number TEXT UNIQUE,
            title TEXT NOT NULL,
            counterparty TEXT,
            amount REAL DEFAULT 0,
            status TEXT DEFAULT 'Черновик',
            owner_id INTEGER,
            department TEXT,
            file_path TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(owner_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS approval_flows (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            department TEXT,
            steps TEXT  -- JSON: [{"step":1, "role":"Юрист", "deadline_days":2}, ...]
        );

        CREATE TABLE IF NOT EXISTS approval_instances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contract_id INTEGER,
            flow_id INTEGER,
            status TEXT DEFAULT 'running',
            started_at TEXT DEFAULT CURRENT_TIMESTAMP,
            finished_at TEXT,
            FOREIGN KEY(contract_id) REFERENCES contracts(id),
            FOREIGN KEY(flow_id) REFERENCES approval_flows(id)
        );

        CREATE TABLE IF NOT EXISTS approval_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            instance_id INTEGER,
            step_order INTEGER,
            role_name TEXT,
            assigned_user_id INTEGER,
            status TEXT DEFAULT 'pending',
            assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
            completed_at TEXT,
            comment TEXT,
            deadline_at TEXT,
            FOREIGN KEY(instance_id) REFERENCES approval_instances(id),
            FOREIGN KEY(assigned_user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT,
            details TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
    ''')

    # Добавление тестовых данных
    try:
        # Организация
        if cur.execute("SELECT COUNT(*) FROM organizations").fetchone()[0] == 0:
            cur.execute(
                "INSERT INTO organizations (name, inn, kpp) VALUES (?, ?, ?)",
                ("ООО «Фастлэнд»", "7712345678", "771201001")
            )

        # Роли
        if cur.execute("SELECT COUNT(*) FROM roles").fetchone()[0] == 0:
            roles = [
                ("Генеральный директор", "Руководитель организации"),
                ("Финансовый директор", "Руководитель финансового отдела"),
                ("Юрист", "Юридическая экспертиза"),
                ("Начальник отдела закупок", "Руководитель отдела закупок"),
                ("Начальник отдела продаж", "Руководитель отдела продаж"),
                ("Коммерческий директор", "Руководитель коммерческой деятельности"),
                ("Администратор", "Администратор системы"),
                ("Служба безопасности", "Проверка контрагентов"),
                ("Отдел логистики", "Логистическая экспертиза")
            ]
            cur.executemany("INSERT INTO roles (name, description) VALUES (?, ?)", roles)

        # Пользователи
        if cur.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            users_data = [
                ("admin", "Администратор Системы", hash_password("admin"), "ИТ", "Администратор", 1),
                ("gen_dir", "Иванов Иван Иванович", hash_password("123"), "Руководство", "Генеральный директор", 1),
                ("finance", "Петров Петр Петрович", hash_password("123"), "Финансы", "Финансовый директор", 1),
                ("lawyer", "Сидорова Мария Ивановна", hash_password("123"), "Юридический", "Юрист", 1),
                ("sales", "Козлов Алексей Владимирович", hash_password("123"), "Продажи", "Начальник отдела продаж", 1),
                ("purchase", "Николаев Дмитрий Сергеевич", hash_password("123"), "Закупки", "Начальник отдела закупок",
                 1),
                ("commercial", "Федорова Ольга Петровна", hash_password("123"), "Коммерция", "Коммерческий директор",
                 1),
                ("security", "Алексеев Сергей Викторович", hash_password("123"), "Безопасность", "Начальник СБ", 1),
                ("logistics", "Орлов Михаил Петрович", hash_password("123"), "Логистика", "Начальник отдела логистики",
                 1)
            ]

            for user in users_data:
                cur.execute(
                    "INSERT INTO users (username, full_name, password, department, position, is_active) VALUES (?, ?, ?, ?, ?, ?)",
                    user
                )
                user_id = cur.lastrowid

                # Назначение ролей
                username = user[0]
                role_map = {
                    "admin": "Администратор",
                    "gen_dir": "Генеральный директор",
                    "finance": "Финансовый директор",
                    "lawyer": "Юрист",
                    "sales": "Начальник отдела продаж",
                    "purchase": "Начальник отдела закупок",
                    "commercial": "Коммерческий директор",
                    "security": "Служба безопасности",
                    "logistics": "Отдел логистики"
                }

                if username in role_map:
                    role_name = role_map[username]
                    cur.execute("SELECT id FROM roles WHERE name = ?", (role_name,))
                    role_result = cur.fetchone()
                    if role_result:
                        cur.execute("INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)",
                                    (user_id, role_result[0]))

        # Маршруты согласования - обновлены согласно бизнес-процессу
        if cur.execute("SELECT COUNT(*) FROM approval_flows").fetchone()[0] == 0:
            flows = [
                ("Закупки", "Маршрут для договоров закупок", "Закупки",
                 '[{"step": 1, "role": "Юрист", "deadline_days": 2}, '
                 '{"step": 1, "role": "Финансовый директор", "deadline_days": 2}, '
                 '{"step": 1, "role": "Служба безопасности", "deadline_days": 2}, '
                 '{"step": 1, "role": "Отдел логистики", "deadline_days": 2}, '
                 '{"step": 2, "role": "Коммерческий директор", "deadline_days": 2}, '
                 '{"step": 3, "role": "Генеральный директор", "deadline_days": 3}]'),

                ("Продажи", "Маршрут для договоров продаж", "Продажи",
                 '[{"step": 1, "role": "Начальник отдела продаж", "deadline_days": 3}, '
                 '{"step": 2, "role": "Юрист", "deadline_days": 2}, '
                 '{"step": 3, "role": "Финансовый директор", "deadline_days": 2}, '
                 '{"step": 4, "role": "Коммерческий директор", "deadline_days": 2}, '
                 '{"step": 5, "role": "Генеральный директор", "deadline_days": 3}]'),

                ("Общий", "Общий маршрут согласования", "Общий",
                 '[{"step": 1, "role": "Юрист", "deadline_days": 2}, '
                 '{"step": 2, "role": "Финансовый директор", "deadline_days": 2}, '
                 '{"step": 3, "role": "Генеральный директор", "deadline_days": 3}]')
            ]

            cur.executemany(
                "INSERT INTO approval_flows (name, description, department, steps) VALUES (?, ?, ?, ?)",
                flows
            )

        # Тестовые договоры
        if cur.execute("SELECT COUNT(*) FROM contracts").fetchone()[0] == 0:
            test_contracts = [
                ("Д-2025-001", "Поставка сырья для производства", "ООО 'Поставщик+'", 1500000.0, 6, "Закупки",
                 "Черновик"),
                ("Д-2025-002", "Реализация готовой продукции", "ТК 'Ашан'", 2500000.0, 5, "Продажи", "Черновик"),
                ("Д-2025-003", "Обслуживание оборудования", "ООО 'СервисПро'", 500000.0, 1, "Общий", "Черновик")
            ]

            cur.executemany(
                "INSERT INTO contracts (contract_number, title, counterparty, amount, owner_id, department, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                test_contracts
            )

        conn.commit()
        log_message("База данных успешно инициализирована с тестовыми данными")

    except Exception as e:
        conn.rollback()
        log_message(f"Ошибка при инициализации БД: {e}")
        raise
    finally:
        conn.close()


# ======================= АВТОРИЗАЦИЯ =======================
def get_active_users_with_roles():
    """Получить список активных пользователей с ролями"""
    try:
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute('''
            SELECT u.id, u.full_name, u.username, u.is_active, u.department,
                   GROUP_CONCAT(r.name, ', ') as roles
            FROM users u
            LEFT JOIN user_roles ur ON u.id = ur.user_id
            LEFT JOIN roles r ON ur.role_id = r.id
            WHERE u.is_active = 1
            GROUP BY u.id
            ORDER BY u.full_name
        ''')
        users = cur.fetchall()
        conn.close()
        return users
    except Exception as e:
        log_message(f"Ошибка получения пользователей: {e}")
        return []


def get_user_roles(user_id):
    """Получить роли пользователя"""
    try:
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT r.name FROM roles r JOIN user_roles ur ON r.id = ur.role_id WHERE ur.user_id = ?",
                    (user_id,))
        roles = [row[0] for row in cur.fetchall()]
        conn.close()
        return roles
    except Exception as e:
        log_message(f"Ошибка получения ролей: {e}")
        return []


class LoginDialog:
    def __init__(self, parent):
        self.result = None
        self.win = tk.Toplevel(parent)
        self.win.title("Вход в систему")
        self.win.resizable(False, False)
        self.win.transient(parent)
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self.on_close)

        # Стилизация
        style = ttk.Style()
        style.configure('Login.TFrame', background='#f5f5f5')
        style.configure('Login.TLabel', background='#f5f5f5', font=('Arial', 10))
        style.configure('Login.TButton', font=('Arial', 10))

        main_frame = ttk.Frame(self.win, padding=30, style='Login.TFrame')
        main_frame.pack(fill="both", expand=True)

        # Заголовок
        ttk.Label(main_frame, text="СИСТЕМА УПРАВЛЕНИЯ ДОГОВОРАМИ",
                  font=("Arial", 14, "bold"), style='Login.TLabel').pack(pady=(0, 10))
        ttk.Label(main_frame, text="ООО «Фастлэнд»",
                  font=("Arial", 12), foreground="#555", style='Login.TLabel').pack(pady=(0, 30))

        # Поле выбора пользователя
        ttk.Label(main_frame, text="Пользователь:", style='Login.TLabel').pack(anchor="w", pady=(0, 5))
        self.user_var = tk.StringVar()
        self.user_combo = ttk.Combobox(main_frame, textvariable=self.user_var, state="readonly", font=('Arial', 10),
                                       width=35)
        self.user_combo.pack(pady=(0, 15))

        # Заполняем список пользователей
        users = get_active_users_with_roles()
        if users:
            self.user_combo['values'] = [f"{u[1]} ({u[2]}) - {u[4] or 'Общий'}" for u in users]
            self.user_combo.current(0)
        else:
            self.user_combo['values'] = ["Нет активных пользователей"]
            self.user_combo.current(0)

        # Поле пароля
        ttk.Label(main_frame, text="Пароль:", style='Login.TLabel').pack(anchor="w", pady=(0, 5))
        self.entry_pass = ttk.Entry(main_frame, width=38, show="●", font=('Arial', 10))
        self.entry_pass.pack(pady=(0, 20))
        self.entry_pass.focus()

        # Сообщения об ошибках
        self.msg_label = ttk.Label(main_frame, text="", foreground="red", style='Login.TLabel')
        self.msg_label.pack(pady=(0, 10))

        # Кнопки
        btn_frame = ttk.Frame(main_frame, style='Login.TFrame')
        btn_frame.pack(pady=10)

        ttk.Button(btn_frame, text="Войти", command=self.login,
                   style='Login.TButton', width=12).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Отмена", command=self.on_close,
                   style='Login.TButton', width=12).pack(side="left", padx=5)

        self.win.bind('<Return>', lambda e: self.login())

        # Центрируем окно после создания всех элементов
        center_window(self.win)

    def login(self):
        selected = self.user_var.get()
        password = self.entry_pass.get()

        if not selected or not password:
            self.msg_label.config(text="Выберите пользователя и введите пароль")
            return

        # Извлекаем логин из выбранного значения
        login = selected.split("(")[1].split(")")[0]

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute(
                "SELECT id, full_name, password, department FROM users WHERE username = ? AND is_active = 1",
                (login,)
            )
            user = cur.fetchone()
            conn.close()

            if user and hash_password(password) == user[2]:
                user_id, full_name, _, department = user
                roles = get_user_roles(user_id)

                self.result = (user_id, full_name, roles, department)
                log_message(f"Успешный вход пользователя: {full_name} ({login})")
                self.win.destroy()
            else:
                self.msg_label.config(text="Неверный пароль")
                log_message(f"Неудачная попытка входа: {login}")

        except Exception as e:
            self.msg_label.config(text="Ошибка подключения к базе данных")
            log_message(f"Ошибка при входе: {e}")

    def on_close(self):
        self.result = None
        self.win.destroy()


# ======================= ОСНОВНОЕ ПРИЛОЖЕНИЕ =======================
class FastlandApp:
    def __init__(self, root, user_id, full_name, roles, department):
        self.root = root
        self.user_id = user_id
        self.full_name = full_name
        self.roles = roles
        self.department = department
        self.is_admin = "Администратор" in roles
        self._exiting = False  # Добавляем флаг выхода

        self.auto_assign_service = AutoAssignService()

        # --- для резиновой верстки таблицы договоров: веса колонок (сумма ≈ 1.0)
        self.contracts_col_weights = [0.06, 0.12, 0.34, 0.16, 0.10, 0.10, 0.06, 0.06]
        self._all_contracts = []  # кэш всех договоров (tuple rows) для фильтрации

        self.root.title(f"Система управления договорами — {full_name} ({department})")

        # Устанавливаем адаптивный размер
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        window_width = min(1200, screen_width - 100)
        window_height = min(700, screen_height - 100)

        center_window_with_size(self.root, window_width, window_height)
        self.root.minsize(800, 500)

        # Устанавливаем обработчик закрытия окна
        self.root.protocol("WM_DELETE_WINDOW", self.confirm_exit)

        self.setup_styles()
        self.create_ui()
        self.load_contracts()
        self.load_tasks()

        log_message(f"Запущено приложение для пользователя: {full_name}")

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')

        # Настройка стилей
        style.configure('Treeview', rowheight=25, font=('Arial', 9))
        style.configure('Treeview.Heading', font=('Arial', 10, 'bold'))
        style.configure('TButton', font=('Arial', 9))
        style.configure('Title.TLabel', font=('Arial', 12, 'bold'))

    def create_ui(self):
        # Главный фрейм
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)

        # Верхняя панель с информацией о пользователе
        top_frame = ttk.Frame(main_frame)
        top_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(top_frame, text=f"👤 {self.full_name} | Отдел: {self.department} | Роли: {', '.join(self.roles)}",
                  font=('Arial', 10)).pack(side="left")

        ttk.Button(top_frame, text="🚪 Выход", command=self.confirm_exit).pack(side="right")

        # Блокнот с вкладками
        notebook = ttk.Notebook(main_frame)
        notebook.pack(fill="both", expand=True)

        # Вкладка договоров
        self.tab_contracts = ttk.Frame(notebook)
        notebook.add(self.tab_contracts, text="📋 Договоры")

        # Вкладка задач
        self.tab_tasks = ttk.Frame(notebook)
        notebook.add(self.tab_tasks, text="📝 Задачи на согласование")

        # Вкладка администрирования (только для админов)
        if self.is_admin:
            self.tab_admin = ttk.Frame(notebook)
            notebook.add(self.tab_admin, text="⚙️ Администрирование")
            self.setup_admin_tab()

        self.setup_contracts_tab()
        self.setup_tasks_tab()

    def attach_tooltips_to_tree(self, tree: ttk.Treeview, delay: int = 450):
        """
        Attach hover tooltips to a Treeview. Shows full text when cell text overflows.
        """
        tooltip = HoverTooltip(self.root, wraplength=700, delay=delay)
        last = {"row": None, "col": None}
        try:
            tree_font = tkfont.nametofont(tree.cget("font"))
        except Exception:
            tree_font = tkfont.Font(family="TkDefaultFont", size=10)

        def motion(event):
            try:
                x, y = event.x, event.y
                region = tree.identify_region(x, y)
                if region != "cell":
                    last["row"], last["col"] = None, None
                    tooltip.cancel()
                    return
                rowid = tree.identify_row(y)
                col = tree.identify_column(x)
                if not rowid or not col:
                    last["row"], last["col"] = None, None
                    tooltip.cancel()
                    return
                if rowid == last["row"] and col == last["col"]:
                    return
                last["row"], last["col"] = rowid, col
                col_index = int(col.replace("#", "")) - 1
                values = tree.item(rowid, "values") or ()
                cell_text = ""
                if 0 <= col_index < len(values):
                    cell_text = str(values[col_index] or "")
                if not cell_text:
                    tooltip.cancel()
                    return
                col_id = tree["columns"][col_index] if col_index < len(tree["columns"]) else None
                try:
                    col_width = tree.column(col_id, option="width") if col_id else None
                except Exception:
                    col_width = None
                try:
                    text_px = tree_font.measure(cell_text)
                except Exception:
                    text_px = len(cell_text) * 7
                if col_width and text_px <= col_width + 8:
                    tooltip.cancel()
                    return
                abs_x = tree.winfo_rootx() + event.x
                abs_y = tree.winfo_rooty() + event.y
                tooltip.schedule(cell_text, abs_x, abs_y)
            except Exception:
                tooltip.cancel()

        def leave(event):
            tooltip.cancel()

        def anyhide(event):
            tooltip.cancel()

        tree.bind("<Motion>", motion, add="+")
        tree.bind("<Leave>", leave, add="+")
        tree.bind("<ButtonPress>", anyhide, add="+")
        tree.bind("<MouseWheel>", anyhide, add="+")
        tree.bind("<Button-4>", anyhide, add="+")
        tree.bind("<Button-5>", anyhide, add="+")

    def setup_contracts_tab(self):
        # Панель инструментов
        toolbar = ttk.Frame(self.tab_contracts)
        toolbar.pack(fill="x", pady=(0, 10))

        # Левый набор кнопок
        buttons = [
            ("➕ Создать договор", self.create_contract),
            ("✏️ Редактировать", self.edit_contract),
            ("🗑️ Удалить", self.delete_contract),
            ("📂 Открыть файл", self.open_contract_file),
            ("✅ На согласование", self.send_for_approval),
            ("📊 Статус", self.show_approval_status),
            ("🔄 Обновить", self.load_contracts)
        ]

        for text, command in buttons:
            ttk.Button(toolbar, text=text, command=command).pack(side="left", padx=2)

        # Правый блок для поиска (аккуратно справа от кнопок)
        search_frame = ttk.Frame(toolbar)
        search_frame.pack(side="right", padx=2)

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        self.search_entry.pack(side="right")

        # placeholder implementation (серый текст подсказки)
        self._search_placeholder = "Поиск по №, наимен., контрагенту, отделу..."
        self._search_has_placeholder = True

        def set_placeholder():
            if not self.search_var.get() and not self._search_has_placeholder:
                self.search_entry.delete(0, tk.END)
                self.search_entry.configure(foreground="#999999")
                self.search_entry.insert(0, self._search_placeholder)
                self._search_has_placeholder = True
                # При установке placeholder показываем ВСЕ договоры
                self.apply_contracts_filter("")

        def clear_placeholder(event=None):
            if self._search_has_placeholder:
                self.search_entry.delete(0, tk.END)
                self.search_entry.configure(foreground="")
                self._search_has_placeholder = False

        def on_focus_out(event=None):
            # При потере фокуса устанавливаем placeholder только если поле пустое
            if not self.search_var.get():
                set_placeholder()

        # Устанавливаем placeholder при старте
        self.search_entry.configure(foreground="#999999")
        self.search_entry.insert(0, self._search_placeholder)

        self.search_entry.bind("<FocusIn>", clear_placeholder)
        self.search_entry.bind("<FocusOut>", on_focus_out)

        # Реагируем на изменение текста поиска (trace)
        def on_search_var(*args):
            text = self.search_var.get()
            if self._search_has_placeholder:
                # Если есть placeholder, игнорируем изменения
                return
            self.apply_contracts_filter(text.strip())

        # trace variable
        self.search_var.trace_add("write", lambda *a: on_search_var())

        # Обработчик нажатия Enter в поле поиска
        def on_search_enter(event):
            if self._search_has_placeholder:
                return
            text = self.search_var.get().strip()
            self.apply_contracts_filter(text)

        self.search_entry.bind("<Return>", on_search_enter)

        # Таблица договоров
        tree_frame = ttk.Frame(self.tab_contracts)
        tree_frame.pack(fill="both", expand=True)

        # сохраняем reference для ресайза колонок
        self._contracts_tree_frame = tree_frame

        columns = ("id", "number", "title", "counterparty", "amount", "status", "department", "file_path")
        self.contracts_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

        headers = ["ID", "Номер", "Наименование", "Контрагент", "Сумма", "Статус", "Отдел", "Файл"]
        # ширины будут устанавливаться пропорционально при ресайзе
        initial_widths = [50, 120, 250, 150, 100, 120, 100, 150]

        for col, header, width in zip(columns, headers, initial_widths):
            self.contracts_tree.heading(col, text=header)
            self.contracts_tree.column(col, width=width, minwidth=40)

        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.contracts_tree.yview)
        self.contracts_tree.configure(yscrollcommand=scrollbar.set)

        self.contracts_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        # Привязываем тултипы для длинных текстов в таблице
        self.attach_tooltips_to_tree(self.contracts_tree, delay=450)

        # Теги для цветового кодирования статусов
        self.contracts_tree.tag_configure('draft', background='#fff3cd')
        self.contracts_tree.tag_configure('pending', background='#d1ecf1')
        self.contracts_tree.tag_configure('approved', background='#d4edda')
        self.contracts_tree.tag_configure('rejected', background='#f8d7da')

        # Двойной клик для открытия файла
        self.contracts_tree.bind('<Double-1>', self.on_contract_double_click)

        # Привязка события изменения размера фрейма таблицы - перерасчет ширин колонок
        def on_frame_configure(event):
            self._adjust_contracts_columns()

        tree_frame.bind("<Configure>", on_frame_configure)

        # Привязка события изменения размера главного окна
        self.root.bind("<Configure>", lambda e: self._adjust_contracts_columns())

    def apply_contracts_filter(self, filter_text: str):
        """Применить фильтр к закэшированному списку договоров (self._all_contracts)."""
        # Если placeholder виден и текст равен подсказке — считаем пустым
        if not filter_text:
            # показываем всё
            for item in self.contracts_tree.get_children():
                self.contracts_tree.delete(item)
            for contract in self._all_contracts:
                contract_id, number, title, counterparty, amount, status, dept, file_path = contract
                formatted_amount = format_amount(amount)
                file_display = os.path.basename(file_path) if file_path else ""
                tag = ''
                if status == 'Черновик':
                    tag = 'draft'
                elif status == 'На согласовании':
                    tag = 'pending'
                elif status == 'Согласован':
                    tag = 'approved'
                elif status == 'Отклонен':
                    tag = 'rejected'
                self.contracts_tree.insert("", "end", values=(
                    contract_id, number, title, counterparty or "",
                    formatted_amount, status, dept or "", file_display
                ), tags=(tag,))
            return

        q = filter_text.lower()
        # удаляем текущие записи
        for item in self.contracts_tree.get_children():
            self.contracts_tree.delete(item)

        for contract in self._all_contracts:
            contract_id, number, title, counterparty, amount, status, dept, file_path = contract
            # ищем соответствие по номеру, названию, контрагенту или отделу
            hay = f"{number or ''} {title or ''} {counterparty or ''} {dept or ''}".lower()
            if q in hay:
                formatted_amount = format_amount(amount)
                file_display = os.path.basename(file_path) if file_path else ""
                tag = ''
                if status == 'Черновик':
                    tag = 'draft'
                elif status == 'На согласовании':
                    tag = 'pending'
                elif status == 'Согласован':
                    tag = 'approved'
                elif status == 'Отклонен':
                    tag = 'rejected'
                self.contracts_tree.insert("", "end", values=(
                    contract_id, number, title, counterparty or "",
                    formatted_amount, status, dept or "", file_display
                ), tags=(tag,))

    def _adjust_contracts_columns(self):
        """Перерасчёт ширин колонок таблицы договоров на основе размеров контейнера и весов."""
        try:
            frame = getattr(self, "_contracts_tree_frame", None)
            if not frame or not frame.winfo_ismapped():
                return
            total_width = frame.winfo_width()
            if total_width <= 0:
                # попробуем взять ширину окна
                total_width = self.root.winfo_width() - 40
            # учтем небольшие отступы для скролла
            total_width = max(total_width - 20, 200)
            weights = getattr(self, "contracts_col_weights", None)
            if not weights or len(weights) != len(self.contracts_tree["columns"]):
                # fallback: равномерно
                n = len(self.contracts_tree["columns"])
                weights = [1.0 / n] * n

            for col, w in zip(self.contracts_tree["columns"], weights):
                new_w = max(int(total_width * w), 50)
                try:
                    self.contracts_tree.column(col, width=new_w)
                except Exception:
                    pass
        except Exception:
            pass

    def setup_tasks_tab(self):
        # Панель инструментов
        toolbar = ttk.Frame(self.tab_tasks)
        toolbar.pack(fill="x", pady=(0, 10))

        ttk.Button(toolbar, text="✅ Утвердить", command=self.approve_task).pack(side="left", padx=2)
        ttk.Button(toolbar, text="❌ Отклонить", command=self.reject_task).pack(side="left", padx=2)
        ttk.Button(toolbar, text="🔄 Обновить", command=self.load_tasks).pack(side="left", padx=2)

        # Таблица задач
        tree_frame = ttk.Frame(self.tab_tasks)
        tree_frame.pack(fill="both", expand=True)

        columns = ("id", "contract_number", "title", "step", "role", "status", "deadline")
        self.tasks_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

        headers = ["ID", "Договор", "Наименование", "Этап", "Роль", "Статус", "Дедлайн"]
        widths = [50, 100, 250, 80, 120, 100, 100]

        for col, header, width in zip(columns, headers, widths):
            self.tasks_tree.heading(col, text=header)
            self.tasks_tree.column(col, width=width)

        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tasks_tree.yview)
        self.tasks_tree.configure(yscrollcommand=scrollbar.set)

        self.tasks_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def setup_admin_tab(self):
        content = ttk.Frame(self.tab_admin, padding=20)
        content.pack(fill="both", expand=True)

        ttk.Label(content, text="Панель администратора", style='Title.TLabel').pack(pady=(0, 20))

        # Кнопки администратора
        admin_buttons = [
            ("👥 Управление пользователями", self.manage_users),
            ("🔄 Сбросить базу данных", self.reset_database),
            ("💾 Создать бэкап", self.create_backup),
            ("📊 Статистика системы", self.show_statistics)
        ]

        for text, command in admin_buttons:
            ttk.Button(content, text=text, command=command, width=25).pack(pady=5)

    def load_contracts(self):
        """Загружает все договора и кэширует их (без фильтра). Для фильтра — используйте apply_contracts_filter."""
        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            if self.is_admin:
                cur.execute('''
                    SELECT id, contract_number, title, counterparty, amount, status, department, file_path
                    FROM contracts 
                    ORDER BY created_at DESC
                ''')
            else:
                cur.execute('''
                    SELECT id, contract_number, title, counterparty, amount, status, department, file_path
                    FROM contracts 
                    WHERE owner_id = ? OR department = ? OR status = 'На согласовании'
                    ORDER BY created_at DESC
                ''', (self.user_id, self.department))

            contracts = cur.fetchall()
            conn.close()

            # Сохраняем весь набор для последующей фильтрации
            self._all_contracts = contracts

            # Вставляем всё сразу (без фильтра)
            for item in self.contracts_tree.get_children():
                self.contracts_tree.delete(item)

            for contract in contracts:
                contract_id, number, title, counterparty, amount, status, dept, file_path = contract
                formatted_amount = format_amount(amount)
                file_display = os.path.basename(file_path) if file_path else ""

                tag = ''
                if status == 'Черновик':
                    tag = 'draft'
                elif status == 'На согласовании':
                    tag = 'pending'
                elif status == 'Согласован':
                    tag = 'approved'
                elif status == 'Отклонен':
                    tag = 'rejected'

                self.contracts_tree.insert("", "end", values=(
                    contract_id, number, title, counterparty or "",
                    formatted_amount, status, dept or "", file_display
                ), tags=(tag,))

            # После загрузки выставляем колонки корректно
            self._adjust_contracts_columns()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить договоры: {e}")
            log_message(f"Ошибка загрузки договоров: {e}")

    def load_tasks(self):
        for item in self.tasks_tree.get_children():
            self.tasks_tree.delete(item)

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            if self.is_admin:
                cur.execute('''
                    SELECT t.id, c.contract_number, c.title, t.step_order, t.role_name, t.status, t.deadline_at
                    FROM approval_tasks t
                    JOIN approval_instances i ON t.instance_id = i.id
                    JOIN contracts c ON i.contract_id = c.id
                    WHERE t.status = 'pending' AND c.status != 'Согласован'
                    ORDER BY t.deadline_at
                ''')
            else:
                cur.execute('''
                    SELECT t.id, c.contract_number, c.title, t.step_order, t.role_name, t.status, t.deadline_at
                    FROM approval_tasks t
                    JOIN approval_instances i ON t.instance_id = i.id
                    JOIN contracts c ON i.contract_id = c.id
                    WHERE t.assigned_user_id = ? AND t.status = 'pending' AND c.status != 'Согласован'
                    ORDER BY t.deadline_at
                ''', (self.user_id,))

            tasks = cur.fetchall()
            conn.close()

            for task in tasks:
                task_id, number, title, step, role, status, deadline = task
                deadline_str = deadline[:10] if deadline else "Не указан"

                self.tasks_tree.insert("", "end", values=(
                    task_id, number, title, step, role, status, deadline_str
                ))

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить задачи: {e}")
            log_message(f"Ошибка загрузки задач: {e}")

    def create_contract(self):
        dialog = ContractDialog(self.root, self.user_id, self.department)
        self.root.wait_window(dialog.win)
        self.load_contracts()

    def edit_contract(self):
        selection = self.contracts_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите договор для редактирования")
            return

        item = self.contracts_tree.item(selection[0])
        contract_id = item['values'][0]

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,))
            contract = cur.fetchone()

            if contract:
                contract_status = contract[5]  # Статус договора

                # Если договор согласован, сбрасываем статус на Черновик
                if contract_status == 'Согласован':
                    if messagebox.askyesno("Подтверждение",
                                           "Договор уже согласован. Редактирование приведет к сбросу статуса в 'Черновик' и потребует нового согласования. Продолжить?"):
                        cur.execute('''
                            UPDATE contracts SET status = 'Черновик', updated_at = CURRENT_TIMESTAMP
                            WHERE id = ?
                        ''', (contract_id,))
                        conn.commit()
                        # Перезагружаем договор с обновленным статусом
                        cur.execute("SELECT * FROM contracts WHERE id = ?", (contract_id,))
                        contract = cur.fetchone()
                        log_message(f"Договор {contract[1]} сброшен в статус 'Черновик' для редактирования")
                    else:
                        conn.close()
                        return

                conn.close()
                dialog = ContractDialog(self.root, self.user_id, self.department, contract)
                self.root.wait_window(dialog.win)
                self.load_contracts()

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные договора: {e}")

    def delete_contract(self):
        selection = self.contracts_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите договор для удаления")
            return

        item = self.contracts_tree.item(selection[0])
        contract_id, number, title = item['values'][0:3]

        if messagebox.askyesno("Подтверждение", f"Удалить договор '{number} - {title}'?"):
            try:
                conn = sqlite3.connect(DB_FILE)
                cur = conn.cursor()
                cur.execute("DELETE FROM contracts WHERE id = ?", (contract_id,))
                conn.commit()
                conn.close()

                messagebox.showinfo("Успех", "Договор удален")
                self.load_contracts()
                log_message(f"Удален договор: {number}")

            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось удалить договор: {e}")

    def open_contract_file(self):
        selection = self.contracts_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите договор для открытия файла")
            return

        item = self.contracts_tree.item(selection[0])
        contract_id = item['values'][0]

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT file_path FROM contracts WHERE id = ?", (contract_id,))
            result = cur.fetchone()
            conn.close()

            if result and result[0]:
                file_path = result[0]
                if open_file(file_path):
                    log_message(f"Открыт файл договора {contract_id}: {file_path}")
            else:
                messagebox.showinfo("Информация", "Для выбранного договора файл не прикреплен")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось открыть файл: {e}")
            log_message(f"Ошибка открытия файла договора {contract_id}: {e}")

    def on_contract_double_click(self, event):
        item = self.contracts_tree.identify('item', event.x, event.y)
        if item:
            self.contracts_tree.selection_set(item)
            self.open_contract_file()

    def send_for_approval(self):
        selection = self.contracts_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите договор для отправки на согласование")
            return

        item = self.contracts_tree.item(selection[0])
        values = item['values']
        contract_id = values[0]
        number = values[1]
        title = values[2]
        status = values[5]

        if status != 'Черновик':
            messagebox.showwarning("Внимание", "Только договоры в статусе 'Черновик' можно отправить на согласование")
            return

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            # УДАЛЯЕМ ПРЕДЫДУЩИЕ ДАННЫЕ СОГЛАСОВАНИЯ (если есть)
            cur.execute('''
                SELECT i.id FROM approval_instances i 
                WHERE i.contract_id = ? AND i.status != 'finished'
            ''', (contract_id,))
            existing_instance = cur.fetchone()

            if existing_instance:
                instance_id = existing_instance[0]
                # Удаляем задачи согласования
                cur.execute('DELETE FROM approval_tasks WHERE instance_id = ?', (instance_id,))
                # Удаляем экземпляр согласования
                cur.execute('DELETE FROM approval_instances WHERE id = ?', (instance_id,))
                log_message(f"Удален предыдущий экземпляр согласования для договора {number}")

            # Получаем отдел договора для определения маршрута
            cur.execute("SELECT department FROM contracts WHERE id = ?", (contract_id,))
            result = cur.fetchone()
            department = result[0] if result else "Общий"

            # Находим подходящий маршрут
            cur.execute("SELECT id, steps FROM approval_flows WHERE department = ?", (department,))
            flow = cur.fetchone()

            if not flow:
                cur.execute("SELECT id, steps FROM approval_flows WHERE department = 'Общий'")
                flow = cur.fetchone()

            if not flow:
                messagebox.showerror("Ошибка", "Не найден подходящий маршрут согласования")
                return

            flow_id, steps_json = flow
            steps = json.loads(steps_json)

            # Создаем НОВЫЙ экземпляр согласования
            cur.execute(
                "INSERT INTO approval_instances (contract_id, flow_id, status) VALUES (?, ?, 'running')",
                (contract_id, flow_id)
            )
            instance_id = cur.lastrowid

            # Создаем задачи согласования только для первого этапа
            first_step = min(step['step'] for step in steps)
            first_steps = [step for step in steps if step['step'] == first_step]

            for step in first_steps:
                role_name = step['role']
                deadline_days = step.get('deadline_days', 3)
                deadline = (datetime.now() + timedelta(days=deadline_days)).strftime('%Y-%m-%d %H:%M:%S')

                assigned_user_id = self.auto_assign_service.get_next_user_by_round_robin(role_name)

                cur.execute('''
                    INSERT INTO approval_tasks 
                    (instance_id, step_order, role_name, assigned_user_id, status, deadline_at)
                    VALUES (?, ?, ?, ?, 'pending', ?)
                ''', (instance_id, step['step'], role_name, assigned_user_id, deadline))

            # Обновляем статус договора
            cur.execute(
                "UPDATE contracts SET status = 'На согласовании', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (contract_id,)
            )

            # Логируем действие
            cur.execute(
                "INSERT INTO audit_log (user_id, action, details) VALUES (?, ?, ?)",
                (self.user_id, 'send_for_approval', f'Договор {number} отправлен на согласование')
            )

            conn.commit()
            conn.close()

            messagebox.showinfo("Успех", "Договор отправлен на согласование")
            self.load_contracts()
            self.load_tasks()
            log_message(f"Договор {number} отправлен на согласование")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось отправить договор на согласование: {e}")
            log_message(f"Ошибка отправки на согласование: {e}")

    def show_approval_status(self):
        selection = self.contracts_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите договор для просмотра статуса")
            return

        item = self.contracts_tree.item(selection[0])
        contract_id, number, title = item['values'][0:3]

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            # Получаем ВСЕ экземпляры согласования для этого договора
            cur.execute('''
                SELECT i.id, f.name, i.status, i.started_at, i.finished_at
                FROM approval_instances i
                JOIN approval_flows f ON i.flow_id = f.id
                WHERE i.contract_id = ?
                ORDER BY i.started_at DESC
            ''', (contract_id,))

            instances = cur.fetchall()

            if not instances:
                messagebox.showinfo("Статус", "Договор не находится на согласовании")
                return

            # Собираем все задачи согласования для всех экземпляров
            all_tasks = []
            for instance in instances:
                instance_id = instance[0]
                cur.execute('''
                    SELECT t.step_order, t.role_name, u.full_name, t.status, 
                           t.completed_at, t.comment, t.assigned_at, t.deadline_at
                    FROM approval_tasks t
                    LEFT JOIN users u ON t.assigned_user_id = u.id
                    WHERE t.instance_id = ?
                    ORDER BY t.step_order, t.assigned_at
                ''', (instance_id,))
                tasks = cur.fetchall()
                all_tasks.extend(tasks)

            conn.close()

            self.show_status_dialog(number, title, instances, all_tasks)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось получить статус согласования: {e}")

    def show_status_dialog(self, number, title, instances, tasks):
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Статус согласования - {number}")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.geometry("900x600")

        main_frame = ttk.Frame(dialog, padding=15)
        main_frame.pack(fill="both", expand=True)

        # Информация о договоре
        info_frame = ttk.LabelFrame(main_frame, text="Информация о договоре", padding=10)
        info_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(info_frame, text=f"Договор: {number}").pack(anchor="w")
        ttk.Label(info_frame, text=f"Наименование: {title}").pack(anchor="w")

        # Информация о текущем согласовании
        current_instance = instances[0]  # Последний экземпляр
        instance_id, flow_name, status, started_at, finished_at = current_instance
        ttk.Label(info_frame, text=f"Текущий маршрут: {flow_name}").pack(anchor="w")
        ttk.Label(info_frame, text=f"Статус: {status}").pack(anchor="w")
        ttk.Label(info_frame, text=f"Начато: {started_at[:10]}").pack(anchor="w")
        if finished_at:
            ttk.Label(info_frame, text=f"Завершено: {finished_at[:10]}").pack(anchor="w")

        # История согласований
        tasks_frame = ttk.LabelFrame(main_frame, text="История согласований", padding=10)
        tasks_frame.pack(fill="both", expand=True)

        columns = ("step", "role", "user", "status", "assigned", "completed", "comment")
        tree = ttk.Treeview(tasks_frame, columns=columns, show="headings", height=15)

        headers = ["Этап", "Роль", "Пользователь", "Статус", "Назначено", "Завершено", "Комментарий"]
        widths = [50, 120, 120, 80, 100, 100, 200]

        for col, header, width in zip(columns, headers, widths):
            tree.heading(col, text=header)
            tree.column(col, width=width)

        for task in tasks:
            step, role, user, status, completed, comment, assigned, deadline = task
            assigned_str = assigned[:10] if assigned else ""
            completed_str = completed[:10] if completed else ""
            user_str = user or "Не назначен"

            # Перевод статусов на русский
            status_ru = {
                'pending': 'Ожидает',
                'approved': 'Утверждено',
                'rejected': 'Отклонено',
                'cancelled': 'Отменено'
            }.get(status, status)

            tree.insert("", "end", values=(
                step, role, user_str, status_ru, assigned_str, completed_str, comment or ""
            ))

        scrollbar = ttk.Scrollbar(tasks_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)

        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        ttk.Button(main_frame, text="Закрыть", command=dialog.destroy).pack(pady=10)

        center_window(dialog)

    def approve_task(self):
        self._process_task(True)

    def reject_task(self):
        self._process_task(False)

    def _process_task(self, approve: bool):
        selection = self.tasks_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите задачу для обработки")
            return

        item = self.tasks_tree.item(selection[0])
        task_id, contract_number, title, step, role = item['values'][0:5]

        dialog = tk.Toplevel(self.root)
        dialog.title("Утверждение задачи" if approve else "Отклонение задачи")
        dialog.transient(self.root)
        dialog.grab_set()

        main_frame = ttk.Frame(dialog, padding=15)
        main_frame.pack(fill="both", expand=True)

        ttk.Label(main_frame, text=f"Договор: {contract_number}", font=('Arial', 10, 'bold')).pack(anchor="w")
        ttk.Label(main_frame, text=f"Этап: {step} - {role}").pack(anchor="w", pady=(5, 0))

        ttk.Label(main_frame, text="Комментарий:").pack(anchor="w", pady=(15, 5))
        comment_text = tk.Text(main_frame, height=6, width=50)
        comment_text.pack(fill="both", expand=True)

        def process():
            comment = comment_text.get("1.0", "end-1c").strip()

            try:
                conn = sqlite3.connect(DB_FILE)
                cur = conn.cursor()

                new_status = "approved" if approve else "rejected"
                completed_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

                cur.execute('''
                    UPDATE approval_tasks 
                    SET status = ?, completed_at = ?, comment = ?
                    WHERE id = ?
                ''', (new_status, completed_at, comment, task_id))

                # Получаем информацию о задаче и инстансе
                cur.execute('''
                    SELECT t.instance_id, t.step_order, i.contract_id, i.flow_id 
                    FROM approval_tasks t
                    JOIN approval_instances i ON t.instance_id = i.id
                    WHERE t.id = ?
                ''', (task_id,))
                task_info = cur.fetchone()
                instance_id, current_step, contract_id, flow_id = task_info

                if approve:
                    # Проверяем, все ли задачи текущего этапа завершены
                    cur.execute('''
                        SELECT COUNT(*) FROM approval_tasks 
                        WHERE instance_id = ? AND step_order = ? AND status = 'pending'
                    ''', (instance_id, current_step))
                    pending_count = cur.fetchone()[0]

                    if pending_count == 0:
                        # Все задачи текущего этапа завершены, проверяем следующий этап
                        cur.execute('''
                            SELECT steps FROM approval_flows WHERE id = ?
                        ''', (flow_id,))
                        flow_result = cur.fetchone()

                        if flow_result:
                            steps = json.loads(flow_result[0])
                            next_step = current_step + 1
                            next_steps = [step for step in steps if step['step'] == next_step]

                            if next_steps:
                                # Создаем задачи для следующего этапа
                                for step_data in next_steps:
                                    role_name = step_data['role']
                                    deadline_days = step_data.get('deadline_days', 3)
                                    deadline = (datetime.now() + timedelta(days=deadline_days)).strftime(
                                        '%Y-%m-%d %H:%M:%S')

                                    assigned_user_id = self.auto_assign_service.get_next_user_by_round_robin(role_name)

                                    cur.execute('''
                                        INSERT INTO approval_tasks 
                                        (instance_id, step_order, role_name, assigned_user_id, status, deadline_at)
                                        VALUES (?, ?, ?, ?, 'pending', ?)
                                    ''', (instance_id, next_step, role_name, assigned_user_id, deadline))
                            else:
                                # Нет следующих этапов - завершаем согласование
                                cur.execute('''
                                    UPDATE approval_instances SET status = 'finished', finished_at = CURRENT_TIMESTAMP
                                    WHERE id = ?
                                ''', (instance_id,))

                                cur.execute('''
                                    UPDATE contracts SET status = 'Согласован', updated_at = CURRENT_TIMESTAMP
                                    WHERE id = ?
                                ''', (contract_id,))
                else:
                    # Задача отклонена - ВАЖНОЕ ИСПРАВЛЕНИЕ: отменяем ВСЕ задачи для этого договора
                    cur.execute('''
                        UPDATE approval_tasks 
                        SET status = 'cancelled', completed_at = CURRENT_TIMESTAMP, 
                            comment = CONCAT(COALESCE(comment, ''), ?)
                        WHERE instance_id = ? AND status = 'pending'
                    ''', (f" | Отменено из-за отклонения задачи {task_id}", instance_id))

                    cur.execute('''
                        UPDATE approval_instances SET status = 'finished', finished_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                    ''', (instance_id,))

                    cur.execute('''
                        UPDATE contracts SET status = 'Черновик', updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                    ''', (contract_id,))

                # Логируем действие
                action = "approve_task" if approve else "reject_task"
                cur.execute(
                    "INSERT INTO audit_log (user_id, action, details) VALUES (?, ?, ?)",
                    (self.user_id, action, f'Задача {task_id} для договора {contract_number}')
                )

                conn.commit()
                conn.close()

                messagebox.showinfo("Успех", "Задача обработана")
                dialog.destroy()
                self.load_tasks()
                self.load_contracts()
                log_message(f"Задача {task_id} {'утверждена' if approve else 'отклонена'}")

            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось обработать задачу: {e}")
                log_message(f"Ошибка обработки задачи: {e}")

        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill="x", pady=10)

        btn_text = "✅ Утвердить" if approve else "❌ Отклонить"
        ttk.Button(btn_frame, text=btn_text, command=process).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Отмена", command=dialog.destroy).pack(side="left", padx=5)

        center_window(dialog)

    def manage_users(self):
        """Открыть диалог управления пользователями"""
        if not self.is_admin:
            messagebox.showwarning("Доступ запрещен", "Эта функция доступна только администраторам")
            return

        UserManagementDialog(self.root)

    def reset_database(self):
        if messagebox.askyesno("Подтверждение",
                               "ВНИМАНИЕ! Это действие удалит все данные и создает новую базу с тестовыми данными. Продолжить?"):
            try:
                if os.path.exists(DB_FILE):
                    os.remove(DB_FILE)
                init_database()
                messagebox.showinfo("Успех", "База данных сброшена")
                self.load_contracts()
                self.load_tasks()
                log_message("База данных сброшена администратором")
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось сбросить базу данных: {e}")

    def create_backup(self):
        try:
            if not os.path.exists(BACKUP_DIR):
                os.makedirs(BACKUP_DIR)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_file = os.path.join(BACKUP_DIR, f"backup_{timestamp}.db")

            import shutil
            shutil.copy2(DB_FILE, backup_file)

            messagebox.showinfo("Успех", f"Бэкап создан: {backup_file}")
            log_message(f"Создан бэкап: {backup_file}")

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось создать бэкап: {e}")

    def show_statistics(self):
        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            cur.execute("SELECT COUNT(*) FROM contracts")
            total_contracts = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM contracts WHERE status = 'На согласовании'")
            pending_contracts = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM approval_tasks WHERE status = 'pending'")
            pending_tasks = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM users WHERE is_active = 1")
            active_users = cur.fetchone()[0]

            conn.close()

            stats = f"""Статистика системы:

• Всего договоров: {total_contracts}
• На согласовании: {pending_contracts}
• Ожидающих задач: {pending_tasks}
• Активных пользователей: {active_users}

Обновлено: {datetime.now().strftime('%d.%m.%Y %H:%M')}"""

            messagebox.showinfo("Статистика системы", stats)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось получить статистику: {e}")

    def confirm_exit(self):
        """Единый метод подтверждения выхода для всех способов закрытия"""
        if self._exiting:
            return

        self._exiting = True

        # Создаем собственное диалоговое окно, чтобы гарантировать его положение поверх всех
        dialog = tk.Toplevel(self.root)
        dialog.title("Подтверждение")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)

        # Центрируем диалог относительно главного окна
        dialog.geometry("300x120")
        dialog.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - 150
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - 60
        dialog.geometry(f"+{x}+{y}")

        # Содержимое диалога
        ttk.Label(dialog, text="Вы уверены, что хотите выйти из системы?",
                  padding=10).pack(pady=10)

        result = [False]  # Используем список для передачи по ссылке

        def on_yes():
            result[0] = True
            dialog.destroy()

        def on_no():
            result[0] = False
            dialog.destroy()

        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=10)

        ttk.Button(btn_frame, text="Да", command=on_yes, width=10).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="Нет", command=on_no, width=10).pack(side="left", padx=5)

        # Устанавливаем фокус на диалог
        dialog.focus_force()

        # Ждем закрытия диалога
        self.root.wait_window(dialog)

        if result[0]:
            self.perform_logout()
        else:
            self._exiting = False

    def perform_logout(self):
        """Выполняет фактический выход из системы"""
        log_message(f"Пользователь {self.full_name} вышел из системы")

        # Безопасно закрываем все дочерние окна
        for child in self.root.winfo_children():
            try:
                if isinstance(child, tk.Toplevel) and child.winfo_exists():
                    child.destroy()
            except tk.TclError:
                pass  # Окно уже уничтожено

        self.root.destroy()


# ======================= ДИАЛОГ РЕДАКТИРОВАНИЯ ДОГОВОРА =======================
class ContractDialog:
    def __init__(self, parent, user_id, user_department, contract=None):
        self.parent = parent
        self.user_id = user_id
        self.user_department = user_department
        self.contract = contract
        self.is_edit = contract is not None

        self.win = tk.Toplevel(parent)
        self.win.title("Редактирование договора" if self.is_edit else "Создание договора")
        self.win.transient(parent)
        self.win.grab_set()

        self.create_widgets()
        if self.is_edit:
            self.load_contract_data()

        center_window(self.win)

    def create_widgets(self):
        main_frame = ttk.Frame(self.win, padding=20)
        main_frame.pack(fill="both", expand=True)

        ttk.Label(main_frame, text="Номер договора:*").grid(row=0, column=0, sticky="w", pady=5)
        self.number_entry = ttk.Entry(main_frame, width=40)
        self.number_entry.grid(row=0, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Наименование:*").grid(row=1, column=0, sticky="w", pady=5)
        self.title_entry = ttk.Entry(main_frame, width=40)
        self.title_entry.grid(row=1, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Контрагент:").grid(row=2, column=0, sticky="w", pady=5)
        self.counterparty_entry = ttk.Entry(main_frame, width=40)
        self.counterparty_entry.grid(row=2, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Сумма:").grid(row=3, column=0, sticky="w", pady=5)
        self.amount_entry = AmountEntry(main_frame, width=40)
        self.amount_entry.grid(row=3, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Отдел:*").grid(row=4, column=0, sticky="w", pady=5)
        self.department_combo = ttk.Combobox(main_frame, width=37, state="readonly")
        self.department_combo['values'] = ("Закупки", "Продажи", "Производство", "Логистика", "ИТ", "Финансы",
                                           "Юридический", "Общий")
        self.department_combo.grid(row=4, column=1, sticky="w", pady=5, padx=(10, 0))
        self.department_combo.set(self.user_department)

        ttk.Label(main_frame, text="Файл договора:").grid(row=5, column=0, sticky="w", pady=5)
        file_frame = ttk.Frame(main_frame)
        file_frame.grid(row=5, column=1, sticky="w", pady=5, padx=(10, 0))

        self.file_path = tk.StringVar()
        self.file_entry = ttk.Entry(file_frame, textvariable=self.file_path, width=30, state="readonly")
        self.file_entry.pack(side="left")

        ttk.Button(file_frame, text="Обзор", command=self.browse_file, width=8).pack(side="left", padx=(5, 0))

        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=6, column=0, columnspan=2, pady=20)

        save_text = "💾 Сохранить изменения" if self.is_edit else "💾 Создать договор"
        ttk.Button(button_frame, text=save_text, command=self.save_contract).pack(side="left", padx=5)
        ttk.Button(button_frame, text="❌ Отмена", command=self.win.destroy).pack(side="left", padx=5)

        ttk.Label(main_frame, text="* - обязательные поля", foreground="gray",
                  font=('Arial', 8)).grid(row=7, column=0, columnspan=2, pady=(10, 0))

    def load_contract_data(self):
        if self.contract:
            contract_id, number, title, counterparty, amount, status, owner_id, department, file_path, created_at, updated_at = self.contract
            self.number_entry.insert(0, number)
            self.title_entry.insert(0, title)
            self.counterparty_entry.insert(0, counterparty or "")
            self.amount_entry.insert(0, format_amount(amount))
            self.department_combo.set(department)
            self.file_path.set(file_path or "")

    def browse_file(self):
        filename = filedialog.askopenfilename(
            title="Выберите файл договора",
            filetypes=[("Все файлы", "*.*"), ("PDF файлы", "*.pdf"), ("Документы Word", "*.doc *.docx")]
        )
        if filename:
            self.file_path.set(filename)

    def save_contract(self):
        number = self.number_entry.get().strip()
        title = self.title_entry.get().strip()
        counterparty = self.counterparty_entry.get().strip()
        amount_text = self.amount_entry.get().strip()
        department = self.department_combo.get().strip()
        file_path = self.file_path.get().strip()

        if not number or not title or not department:
            messagebox.showwarning("Внимание", "Заполните обязательные поля (отмечены *)")
            return

        try:
            amount = parse_amount(amount_text) if amount_text else 0.0

            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()

            if self.is_edit:
                cur.execute('''
                    UPDATE contracts 
                    SET contract_number = ?, title = ?, counterparty = ?, amount = ?, 
                        department = ?, file_path = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (number, title, counterparty or None, amount, department, file_path or None, self.contract[0]))
                action_msg = "Договор обновлен"
            else:
                cur.execute('''
                    INSERT INTO contracts 
                    (contract_number, title, counterparty, amount, owner_id, department, file_path, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'Черновик')
                ''', (number, title, counterparty or None, amount, self.user_id, department, file_path or None))
                action_msg = "Договор создан"

            conn.commit()
            conn.close()

            messagebox.showinfo("Успех", action_msg)
            log_message(f"{action_msg}: {number}")
            self.win.destroy()

        except sqlite3.IntegrityError:
            messagebox.showerror("Ошибка", "Договор с таким номером уже существует")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить договор: {e}")


# ======================= ДИАЛОГ УПРАВЛЕНИЯ ПОЛЬЗОВАТЕЛЯМИ =======================
class UserManagementDialog:
    def __init__(self, parent):
        self.parent = parent
        self.win = tk.Toplevel(parent)
        self.win.title("Управление пользователями")
        self.win.geometry("800x600")
        self.win.transient(parent)
        self.win.grab_set()

        self.create_widgets()
        self.load_users()
        center_window(self.win)

    def create_widgets(self):
        main_frame = ttk.Frame(self.win, padding=15)
        main_frame.pack(fill="both", expand=True)

        # Панель инструментов
        toolbar = ttk.Frame(main_frame)
        toolbar.pack(fill="x", pady=(0, 10))

        ttk.Button(toolbar, text="➕ Добавить пользователя",
                   command=self.add_user).pack(side="left", padx=2)
        ttk.Button(toolbar, text="✏️ Редактировать",
                   command=self.edit_user).pack(side="left", padx=2)
        ttk.Button(toolbar, text="🗑️ Удалить",
                   command=self.delete_user).pack(side="left", padx=2)
        ttk.Button(toolbar, text="🔄 Обновить",
                   command=self.load_users).pack(side="left", padx=2)

        # Таблица пользователей
        tree_frame = ttk.Frame(main_frame)
        tree_frame.pack(fill="both", expand=True)

        columns = ("id", "username", "full_name", "department", "position", "status", "roles")
        self.users_tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)

        headers = ["ID", "Логин", "ФИО", "Отдел", "Должность", "Статус", "Роли"]
        widths = [50, 100, 200, 120, 150, 80, 200]

        for col, header, width in zip(columns, headers, widths):
            self.users_tree.heading(col, text=header)
            self.users_tree.column(col, width=width)

        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.users_tree.yview)
        self.users_tree.configure(yscrollcommand=scrollbar.set)

        self.users_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def load_users(self):
        for item in self.users_tree.get_children():
            self.users_tree.delete(item)

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute('''
                SELECT u.id, u.username, u.full_name, u.department, u.position, 
                       CASE WHEN u.is_active = 1 THEN 'Активен' ELSE 'Неактивен' END as status,
                       GROUP_CONCAT(r.name, ', ') as roles
                FROM users u
                LEFT JOIN user_roles ur ON u.id = ur.user_id
                LEFT JOIN roles r ON ur.role_id = r.id
                GROUP BY u.id
                ORDER BY u.full_name
            ''')
            users = cur.fetchall()
            conn.close()

            for user in users:
                self.users_tree.insert("", "end", values=user)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить пользователей: {e}")

    def add_user(self):
        self._show_user_dialog()

    def edit_user(self):
        selection = self.users_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите пользователя для редактирования")
            return

        item = self.users_tree.item(selection[0])
        user_id = item['values'][0]

        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            user = cur.fetchone()

            cur.execute('''
                SELECT r.name 
                FROM roles r 
                JOIN user_roles ur ON r.id = ur.role_id 
                WHERE ur.user_id = ?
            ''', (user_id,))
            user_roles = [row[0] for row in cur.fetchall()]
            conn.close()

            self._show_user_dialog(user, user_roles)

        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить данные пользователя: {e}")

    def delete_user(self):
        selection = self.users_tree.selection()
        if not selection:
            messagebox.showwarning("Внимание", "Выберите пользователя для удаления")
            return

        item = self.users_tree.item(selection[0])
        user_id, username, full_name = item['values'][0:3]

        if messagebox.askyesno("Подтверждение",
                               f"Удалить пользователя '{full_name}' ({username})?\n\nВнимание: Это действие нельзя отменить."):
            try:
                conn = sqlite3.connect(DB_FILE)
                cur = conn.cursor()

                # Удаляем связи с ролями
                cur.execute("DELETE FROM user_roles WHERE user_id = ?", (user_id,))
                # Удаляем пользователя
                cur.execute("DELETE FROM users WHERE id = ?", (user_id,))

                conn.commit()
                conn.close()

                messagebox.showinfo("Успех", "Пользователь удален")
                self.load_users()
                log_message(f"Удален пользователь: {full_name} ({username})")

            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось удалить пользователя: {e}")

    def _show_user_dialog(self, user=None, user_roles=None):
        dialog = tk.Toplevel(self.win)
        dialog.title("Редактирование пользователя" if user else "Добавление пользователя")
        dialog.transient(self.win)
        dialog.grab_set()

        main_frame = ttk.Frame(dialog, padding=20)
        main_frame.pack(fill="both", expand=True)

        # Поля формы
        ttk.Label(main_frame, text="Логин:*").grid(row=0, column=0, sticky="w", pady=5)
        username_entry = ttk.Entry(main_frame, width=30)
        username_entry.grid(row=0, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="ФИО:*").grid(row=1, column=0, sticky="w", pady=5)
        full_name_entry = ttk.Entry(main_frame, width=30)
        full_name_entry.grid(row=1, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Пароль:*").grid(row=2, column=0, sticky="w", pady=5)
        password_entry = ttk.Entry(main_frame, width=30, show="●")
        password_entry.grid(row=2, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Отдел:").grid(row=3, column=0, sticky="w", pady=5)
        department_combo = ttk.Combobox(main_frame, width=27, state="readonly")
        department_combo['values'] = ("Руководство", "Финансы", "Юридический", "Продажи",
                                      "Закупки", "Коммерция", "Безопасность", "Логистика", "ИТ", "Общий")
        department_combo.grid(row=3, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Должность:").grid(row=4, column=0, sticky="w", pady=5)
        position_entry = ttk.Entry(main_frame, width=30)
        position_entry.grid(row=4, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(main_frame, text="Статус:").grid(row=5, column=0, sticky="w", pady=5)
        status_var = tk.StringVar(value="Активен")
        ttk.Radiobutton(main_frame, text="Активен", variable=status_var, value="Активен").grid(row=5, column=1,
                                                                                               sticky="w", padx=(10, 0))
        ttk.Radiobutton(main_frame, text="Неактивен", variable=status_var, value="Неактивен").grid(row=5, column=2,
                                                                                                   sticky="w")

        # Список ролей
        ttk.Label(main_frame, text="Роли:").grid(row=6, column=0, sticky="nw", pady=5)
        roles_frame = ttk.Frame(main_frame)
        roles_frame.grid(row=6, column=1, columnspan=2, sticky="w", pady=5, padx=(10, 0))

        # Получаем все доступные роли
        try:
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT id, name FROM roles ORDER BY name")
            all_roles = cur.fetchall()
            conn.close()
        except:
            all_roles = []

        role_vars = {}
        for i, (role_id, role_name) in enumerate(all_roles):
            var = tk.BooleanVar()
            if user_roles and role_name in user_roles:
                var.set(True)
            role_vars[role_id] = var
            cb = ttk.Checkbutton(roles_frame, text=role_name, variable=var)
            cb.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 20))

        # Заполняем данные если редактируем
        if user:
            user_id, username, full_name, password, department, position, is_active = user[:7]
            username_entry.insert(0, username)
            full_name_entry.insert(0, full_name)
            department_combo.set(department or "")
            position_entry.insert(0, position or "")
            status_var.set("Активен" if is_active else "Неактивен")
            password_entry.insert(0, "        ")  # Заглушка для пароля

        def save_user():
            username = username_entry.get().strip()
            full_name = full_name_entry.get().strip()
            password = password_entry.get().strip()
            department = department_combo.get().strip()
            position = position_entry.get().strip()
            is_active = 1 if status_var.get() == "Активен" else 0

            if not username or not full_name:
                messagebox.showwarning("Внимание", "Заполните обязательные поля (Логин и ФИО)")
                return

            if not user and not password:
                messagebox.showwarning("Внимание", "Введите пароль для нового пользователя")
                return

            try:
                conn = sqlite3.connect(DB_FILE)
                cur = conn.cursor()

                if user:
                    # Обновление существующего пользователя
                    update_data = [username, full_name, department or None, position or None, is_active, user[0]]
                    if password and password != "        ":  # Если пароль изменен
                        update_sql = '''UPDATE users SET username=?, full_name=?, password=?, 
                                      department=?, position=?, is_active=? WHERE id=?'''
                        update_data.insert(2, hash_password(password))
                    else:
                        update_sql = '''UPDATE users SET username=?, full_name=?, department=?, 
                                      position=?, is_active=? WHERE id=?'''

                    cur.execute(update_sql, update_data)
                    user_id = user[0]
                    action_msg = "Пользователь обновлен"
                else:
                    # Создание нового пользователя
                    hashed_password = hash_password(password)
                    cur.execute('''INSERT INTO users (username, full_name, password, department, position, is_active)
                                VALUES (?, ?, ?, ?, ?, ?)''',
                                (username, full_name, hashed_password, department or None, position or None, is_active))
                    user_id = cur.lastrowid
                    action_msg = "Пользователь создан"

                # Обновляем роли
                cur.execute("DELETE FROM user_roles WHERE user_id = ?", (user_id,))
                for role_id, var in role_vars.items():
                    if var.get():
                        cur.execute("INSERT INTO user_roles (user_id, role_id) VALUES (?, ?)",
                                    (user_id, role_id))

                conn.commit()
                conn.close()

                messagebox.showinfo("Успех", action_msg)
                self.load_users()
                dialog.destroy()
                log_message(f"{action_msg}: {full_name} ({username})")

            except sqlite3.IntegrityError:
                messagebox.showerror("Ошибка", "Пользователь с таким логином уже существует")
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось сохранить пользователя: {e}")

        # Кнопки
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=7, column=0, columnspan=3, pady=20)

        save_text = "💾 Сохранить изменения" if user else "💾 Создать пользователя"
        ttk.Button(button_frame, text=save_text, command=save_user).pack(side="left", padx=5)
        ttk.Button(button_frame, text="❌ Отмена", command=dialog.destroy).pack(side="left", padx=5)

        ttk.Label(main_frame, text="* - обязательные поля", foreground="gray",
                  font=('Arial', 8)).grid(row=8, column=0, columnspan=3, pady=(10, 0))

        center_window(dialog)


# ======================= ЗАПУСК ПРИЛОЖЕНИЯ =======================
def main():
    init_database()

    root = tk.Tk()
    root.title("Система управления договорами - ООО «Фастлэнд»")
    # делаем окно резиновым (чтобы можно было растягивать)
    root.resizable(True, True)

    # Создаем главное окно приложения
    app_window = None
    current_user = None

    def start_app():
        nonlocal app_window, current_user

        login_dialog = LoginDialog(root)
        root.wait_window(login_dialog.win)

        if login_dialog.result:
            user_id, full_name, roles, department = login_dialog.result
            current_user = full_name

            # Скрываем стартовое окно
            root.withdraw()

            # Создаем новое окно приложения
            app_window = tk.Toplevel(root)
            app_window.title(f"Система управления договорами — {full_name}")

            # Не устанавливаем протокол WM_DELETE_WINDOW - пусть приложение само обрабатывает закрытие
            app = FastlandApp(app_window, user_id, full_name, roles, department)

            # Ждем закрытия окна приложения
            app_window.wait_window(app_window)

            # Когда окно приложения закрыто, показываем стартовое окно
            if root.winfo_exists():
                root.deiconify()
                current_user = None

    start_frame = ttk.Frame(root, padding=40)
    start_frame.pack(fill="both", expand=True)

    ttk.Label(start_frame, text="СИСТЕМА УПРАВЛЕНИЯ ДОГОВОРАМИ",
              font=("Arial", 16, "bold")).pack(pady=(0, 10))

    ttk.Label(start_frame, text="ООО «Фастлэнд»",
              font=("Arial", 14)).pack(pady=(0, 5))

    ttk.Label(start_frame, text="Производство готовых блюд и полуфабрикатов",
              font=("Arial", 10), foreground="#555").pack(pady=(0, 30))

    ttk.Button(start_frame, text="🚀 Войти в систему",
               command=start_app,
               width=20).pack(pady=10)

    ttk.Button(start_frame, text="❌ Выход",
               command=root.destroy, width=20).pack(pady=5)

    info_text = """Для входа используйте тестовые учетные записи:

• Администратор: admin / admin
• Генеральный директор: gen_dir / 123  
• Юрист: lawyer / 123
• Финансовый директор: finance / 123

Версия 3.5 | Разработано для дипломной работы"""

    ttk.Label(start_frame, text=info_text,
              foreground="gray", justify="center").pack(side="bottom", pady=20)

    center_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()