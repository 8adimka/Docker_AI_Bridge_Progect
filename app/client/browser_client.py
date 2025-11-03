import asyncio
import json
import os
from typing import Optional

from dotenv import load_dotenv
from playwright.async_api import Page, async_playwright

# Загружаем переменные окружения из .env файла
load_dotenv()

CHATGPT_URL = "https://chatgpt.com/"
WAIT_TIMEOUT = 45000  # 45 секунд в миллисекундах для Playwright

# Определяем пути в зависимости от режима запуска
RUN_MODE = os.getenv("RUN_MODE", "docker")

if RUN_MODE == "docker":
    # Docker режим
    COOKIES_PATH = "/app/session/cookies.json"
    DEBUG_PATH = "/app/debug"
else:
    # Локальный режим
    COOKIES_PATH = "./session/cookies.json"
    DEBUG_PATH = "./debug"


class BrowserClient:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page: Page | None = None
        self.context = None
        self.auth_data = {
            "email": os.getenv("EMAIL_ADDRESS", ""),
            "password": os.getenv("PASSWORD", ""),
            "verification_code": "",
        }
        self.auth_status = {
            "status": "not_authenticated",
            "email_provided": False,
            "password_provided": False,
            "code_provided": False,
            "browser_initialized": False,
        }

    async def initialize(self):
        """Инициализация браузера с конфигурируемым запуском"""
        self.playwright = await async_playwright().start()

        # Конфигурация в зависимости от режима запуска
        if RUN_MODE == "docker":
            # Docker режим - headless с оптимизацией для контейнеров
            headless = True
            args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-features=VizDisplayCompositor",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
                "--no-sandbox",  # Обязательно для Docker
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",  # Для стабильности в контейнерах
                "--remote-debugging-port=0",  # Отключаем remote debugging
                "--disable-web-security",  # Отключаем CORS для стабильности
                "--disable-features=TranslateUI",  # Отключаем перевод
                "--disable-ipc-flooding-protection",  # Для стабильности в контейнерах
                "--disable-default-apps",  # Отключаем стандартные приложения
                "--disable-extensions",  # Отключаем расширения
                "--disable-component-extensions-with-background-pages",  # Отключаем фоновые страницы
                "--disable-background-networking",  # Отключаем фоновые сетевые запросы
                "--disable-sync",  # Отключаем синхронизацию
                "--disable-translate",  # Отключаем перевод
                "--disable-client-side-phishing-detection",  # Отключаем детектирование фишинга
                "--disable-popup-blocking",  # Отключаем блокировку всплывающих окон
                "--disable-prompt-on-repost",  # Отключаем запросы при повторной отправке
                "--disable-hang-monitor",  # Отключаем мониторинг зависаний
                "--disable-background-timer-throttling",  # Отключаем троттлинг таймеров
                "--disable-renderer-backgrounding",  # Отключаем фоновый рендеринг
                "--disable-backgrounding-occluded-windows",  # Отключаем фоновую обработку окон
                "--disable-accelerated-2d-canvas",  # Отключаем ускоренный canvas
                "--disable-accelerated-jpeg-decoding",  # Отключаем ускоренное декодирование JPEG
                "--disable-accelerated-mjpeg-decode",  # Отключаем ускоренное декодирование MJPEG
                "--disable-accelerated-video-decode",  # Отключаем ускоренное декодирование видео
                "--disable-partial-raster",  # Отключаем частичный растеризатор
                "--disable-skia-runtime-opts",  # Отключаем оптимизации Skia
                "--disable-composited-antialiasing",  # Отключаем композитное сглаживание
                "--disable-canvas-aa",  # Отключаем сглаживание canvas
                "--disable-2d-canvas-clip-aa",  # Отключаем сглаживание клипа canvas
                "--disable-gl-drawing-for-tests",  # Отключаем GL рисование для тестов
            ]
        else:
            # Локальный режим - видимый браузер с минимальными аргументами
            headless = False
            args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-features=VizDisplayCompositor",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
            ]

        print(f"🔄 Инициализация браузера в режиме: {RUN_MODE} (headless={headless})")

        self.browser = await self.playwright.chromium.launch(
            headless=headless,
            args=args,
        )

        # Создаем контекст с пользовательским агентом
        self.context = await self.browser.new_context(
            viewport={"width": 1280, "height": 720},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            ignore_https_errors=True,  # Игнорируем HTTPS ошибки
            java_script_enabled=True,
            bypass_csp=True,  # Обходим CSP для стабильности
        )

        self.page = await self.context.new_page()

        # Устанавливаем таймауты для страницы
        self.page.set_default_timeout(30000)  # 30 секунд по умолчанию
        self.page.set_default_navigation_timeout(45000)  # 45 секунд для навигации

        # Отключаем обнаружение автоматизации
        await self.page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined,
            });
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en'],
            });
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5],
            });
        """)

        self.auth_status["browser_initialized"] = True

    async def open_chatgpt(self):
        """Открывает ChatGPT и ждет загрузки"""
        if not self.page:
            raise RuntimeError("Browser page is not initialized")

        await self.page.goto(CHATGPT_URL, wait_until="networkidle")

        # Ждем загрузки страницы
        await self.page.wait_for_load_state("networkidle")

        # Обрабатываем все возможные всплывающие окна
        await self._handle_popups()

        # Пробуем разные селекторы для поля ввода
        selectors = [
            "textarea",
            "[data-testid='send-button']",
            "[placeholder*='Ask']",
            "[placeholder*='Message']",
            "[contenteditable='true']",
            ".prose",
        ]

        for selector in selectors:
            try:
                await self.page.wait_for_selector(selector, timeout=900)
                print(f"Найден элемент с селектором: {selector}")
                break
            except Exception:
                continue
        else:
            # Если не нашли стандартные селекторы, попробуем найти любой интерактивный элемент
            try:
                await self.page.wait_for_selector(
                    "button, input, textarea", timeout=1000
                )
                print("Найден интерактивный элемент")
            except Exception as e:
                print(f"Ошибка при загрузке ChatGPT: {e}")
                # Сохраняем скриншот для отладки
                try:
                    debug_path = os.path.join(DEBUG_PATH, "chatgpt_debug.png")
                    os.makedirs(os.path.dirname(debug_path), exist_ok=True)
                    await self.page.screenshot(path=debug_path)
                    print(f"Скриншот сохранен в {debug_path}")
                except Exception:
                    print("Не удалось сохранить скриншот")
                raise

        print("ChatGPT успешно загружен")

    async def _handle_popups(self):
        """Обрабатывает только настоящие всплывающие окна (cookie, согласия, активации)"""
        if not self.page:
            return

        print("Проверяем наличие всплывающих окон...")

        # Список селекторов только для настоящих всплывающих окон
        popup_selectors = [
            # Cookie и согласия (высший приоритет)
            "button:has-text('Accept all')",
            "button:has-text('Принять все')",
            "button:has-text('Accept cookies')",
            "button:has-text('Принять cookies')",
            "button:has-text('I agree')",
            "button:has-text('Я согласен')",
            # Кнопки Enable и активации
            "button:has-text('Enable')",
            "button:has-text('Включить')",
            "button:has-text('Activate')",
            "button:has-text('Активировать')",
            "button:has-text('Allow')",
            "button:has-text('Разрешить')",
            "button:has-text('Accept')",
            "button:has-text('Принять')",
            "button:has-text('Agree')",
            "button:has-text('Согласиться')",
            # Другие кнопки (только для настоящих всплывающих окон)
            "button:has-text('Got it')",
            "button:has-text('Понятно')",
            "button:has-text('OK')",
            "button:has-text('ОК')",
            "button:has-text('Dismiss')",
            "button:has-text('Отклонить')",
            "button:has-text('Not now')",
            "button:has-text('Не сейчас')",
            "button:has-text('Later')",
            "button:has-text('Позже')",
        ]

        handled_popups = 0
        max_attempts = 1  # Только одна попытка для восстановленных сессий

        for attempt in range(max_attempts):
            popup_found = False

            for selector in popup_selectors:
                try:
                    # Ищем элемент с очень коротким таймаутом
                    element = await self.page.wait_for_selector(selector, timeout=500)

                    if element:
                        is_visible = await element.is_visible()
                        is_enabled = await element.is_enabled()

                        if is_visible and is_enabled:
                            print(f"Найдено всплывающее окно с селектором: {selector}")

                            # Кликаем на элемент
                            await element.click()
                            print(f"Нажата кнопка: {selector}")
                            handled_popups += 1
                            popup_found = True

                            # Короткая пауза после клика
                            await asyncio.sleep(0.3)

                            # Прерываем цикл по селекторам и начинаем заново
                            break

                except Exception:
                    # Игнорируем ошибки поиска элементов
                    continue

            # Если в этой попытке не нашли поп-апов, выходим
            if not popup_found:
                break

        if handled_popups > 0:
            print(f"✅ Обработано всплывающих окон: {handled_popups}")
        else:
            print("ℹ️ Всплывающие окна не найдены")

    async def _provide_email(self):
        if not self.page:
            raise RuntimeError("Browser page is not initialized")

        """Вводит email на странице аутентификации"""
        try:
            email_input = await self.page.wait_for_selector(
                "input[type='email'], input[name='email'], input[placeholder*='email'], input[placeholder*='Email']",
                timeout=5000,
            )

            if not self.auth_data["email"] or not email_input:
                print("❌ Email не установлен")
                return False

            await email_input.fill(self.auth_data["email"])
            print("✅ Введен email")
            await asyncio.sleep(1)

            # Ищем кнопку Continue под полем ввода email
            continue_selectors = [
                "button[type='submit']:has-text('Continue')",
                "button[type='submit']:has-text('Продолжить')",
                "button:has-text('Continue'):not(:has-text('Google'))",
                "button:has-text('Продолжить'):not(:has-text('Google'))",
                "[data-testid*='continue']",
                "[data-action*='continue']",
                "[id*='continue']",
                "[class*='continue']",
                "button:has-text('Continue')",
                "button:has-text('Продолжить')",
                "button[type='submit']",
            ]

            continue_button = None
            for selector in continue_selectors:
                try:
                    continue_button = await self.page.wait_for_selector(
                        selector, timeout=2000
                    )
                    # Проверяем, что кнопка видима и кликабельна
                    if continue_button:
                        is_visible = await continue_button.is_visible()
                        is_enabled = await continue_button.is_enabled()
                        if is_visible and is_enabled:
                            print(
                                f"✅ Найдена кнопка Continue с селектором: {selector}"
                            )
                            break
                        else:
                            continue_button = None
                except Exception:
                    continue

            if continue_button:
                await continue_button.click()
                print("✅ Нажата кнопка Continue после email")
                await asyncio.sleep(1)
                self.auth_status["email_provided"] = True
                return True
            else:
                print("❌ Кнопка Continue не найдена или не кликабельна")
                return False

        except Exception as e:
            print(f"❌ Ошибка при вводе email: {e}")
            return False

    async def _provide_password(self):
        """Вводит пароль на странице аутентификации"""
        try:
            # Добавляем больше селекторов для поиска поля пароля
            password_selectors = [
                "input[type='password']:not([aria-hidden])",
                "input[name='password']:not([aria-hidden])",
                "input[placeholder*='password']",
                "input[placeholder*='пароль']",
                "input[data-testid*='password']",
                "input[jsname*='password']",
                "input[autocomplete='current-password']",
                "input[type='password'][tabindex='0']",
                "input[type='password']:visible",
            ]

            password_input = None

            if not self.page:
                print("❌ Page object is not initialized")
                return False

            for selector in password_selectors:
                try:
                    password_input = await self.page.wait_for_selector(
                        selector, timeout=1000
                    )
                    print(f"✅ Найдено поле пароля с селектором: {selector}")
                    break
                except Exception:
                    continue

            if not password_input:
                # Если не нашли стандартными селекторами, попробуем найти по XPath
                try:
                    password_input = await self.page.wait_for_selector(
                        "xpath=//input[@type='password' and not(@aria-hidden='true')]",
                        timeout=1000,
                    )
                    print("✅ Найдено поле пароля через XPath")
                except Exception:
                    print("❌ Не удалось найти поле ввода пароля")
                    return False

            if not self.auth_data["password"] or not password_input:
                print("❌ Пароль не установлен")
                return False

            await password_input.fill(self.auth_data["password"])
            print("✅ Введен пароль")
            await asyncio.sleep(1)

            # Ищем кнопку Continue для пароля
            continue_selectors = [
                "button:has-text('Continue')",
                "button:has-text('Продолжить')",
                "button[type='submit']",
                "button[data-testid*='continue']",
                "button[jsname*='submit']",
            ]

            continue_button = None
            for selector in continue_selectors:
                try:
                    continue_button = await self.page.wait_for_selector(
                        selector, timeout=1000
                    )
                    print(f"✅ Найдена кнопка Continue с селектором: {selector}")
                    break
                except Exception:
                    continue

            if continue_button:
                await continue_button.click()
                print("✅ Нажата кнопка Continue после пароля")
                await asyncio.sleep(5)  # Ждем завершения аутентификации
            else:
                print("❌ Кнопка Continue не найдена, пробуем нажать Enter")
                await password_input.press("Enter")
                await asyncio.sleep(5)

            self.auth_status["password_provided"] = True
            return True

        except Exception as e:
            print(f"❌ Ошибка при вводе пароля: {e}")
            return False

    async def _handle_verification_code(self):
        """Обрабатывает ввод кода подтверждения с почты, если требуется"""
        if not self.page:
            return False

        try:
            # Проверяем, появилось ли сообщение о необходимости ввода кода
            verification_selectors = [
                "input[type='text'][placeholder*='Code']",
                "input[type='text'][placeholder*='код']",
                "input[name='code']",
                "input[data-testid*='code']",
                "input[placeholder*='Enter code']",
                "input[placeholder*='Введите код']",
            ]

            code_input = None
            for selector in verification_selectors:
                try:
                    code_input = await self.page.wait_for_selector(
                        selector, timeout=1000
                    )
                    print(
                        f"✅ Найдено поле для ввода кода подтверждения с селектором: {selector}"
                    )
                    break
                except Exception:
                    continue

            if code_input:
                if not self.auth_data["verification_code"]:
                    print("ℹ️ Требуется код подтверждения, но он не установлен")
                    self.auth_status["status"] = "waiting_code"
                    return False

                await code_input.fill(self.auth_data["verification_code"])
                print("✅ Введен код подтверждения")
                await asyncio.sleep(1)

                # Ищем кнопку Continue для кода подтверждения
                continue_selectors = [
                    "button:has-text('Continue')",
                    "button:has-text('Продолжить')",
                    "button[type='submit']",
                    "button[data-testid*='continue']",
                ]

                continue_button = None
                for selector in continue_selectors:
                    try:
                        continue_button = await self.page.wait_for_selector(
                            selector, timeout=1100
                        )
                        print(
                            f"✅ Найдена кнопка Continue для кода подтверждения с селектором: {selector}"
                        )
                        break
                    except Exception:
                        continue

                if continue_button:
                    await continue_button.click()
                    print("✅ Нажата кнопка Continue после кода подтверждения")
                    await asyncio.sleep(4)  # Ждем завершения проверки
                else:
                    print("❌ Кнопка Continue не найдена, пробуем нажать Enter")
                    await code_input.press("Enter")
                    await asyncio.sleep(4)

                self.auth_status["code_provided"] = True
                self.auth_status["status"] = "completed"
                print("✅ Код подтверждения успешно обработан, авторизация завершена!")

                # Ждем 2.5 секунды для завершения навигации после авторизации
                print("⏳ Ждем завершения навигации после авторизации...")
                await asyncio.sleep(2.5)

                # Сохраняем сессию после успешной авторизации
                await self.save_session_cookies()
                print("✅ Сессия сохранена после успешной авторизации")
                return True

            # Если поле для кода не найдено, значит код не требуется
            # В этом случае авторизация уже завершена, сохраняем сессию
            self.auth_status["status"] = "completed"
            await self.save_session_cookies()
            print("✅ Авторизация завершена без кода подтверждения, сессия сохранена")
            return True

        except Exception as e:
            print(f"ℹ️ Ошибка при обработке кода подтверждения: {e}")
            return False

    async def set_verification_code(self, code: str):
        """Устанавливает код подтверждения для аутентификации"""
        self.auth_data["verification_code"] = code

    async def set_auth_data(
        self,
        email: Optional[str] = None,
        password: Optional[str] = None,
        verification_code: Optional[str] = None,
    ):
        """Устанавливает данные для аутентификации"""
        if email is not None:
            self.auth_data["email"] = email
        if password is not None:
            self.auth_data["password"] = password
        if verification_code is not None:
            self.auth_data["verification_code"] = verification_code

    async def start_authentication_until_code(self):
        """Выполняет авторизацию до этапа получения кода подтверждения"""
        print("🔄 Начинаю авторизацию до этапа кода подтверждения...")

        if not self.auth_data["email"] or not self.auth_data["password"]:
            print("❌ Email или пароль не установлены")
            return False

        try:
            # Ищем кнопку Log In
            login_selectors = [
                "button:has-text('Log in')",
                "button:has-text('Войти')",
                "a:has-text('Log in')",
                "a:has-text('Войти')",
                "[data-testid='mobile-login-button']",
                "[data-testid='login-button']",
            ]

            login_button = None

            if not self.page:
                print("❌ Page object is not initialized")
                return False

            for selector in login_selectors:
                try:
                    login_button = await self.page.wait_for_selector(
                        selector, timeout=1000
                    )
                    if login_button:
                        print(f"✅ Найдена кнопка Log In с селектором: {selector}")
                        break
                except Exception:
                    continue

            if login_button:
                await login_button.click()
                print("✅ Нажата кнопка Log In")
                await asyncio.sleep(2)
            else:
                print(
                    "ℹ️ Кнопка Log In не найдена. Проверяем, авторизован ли пользователь..."
                )
                # Проверяем, действительно ли пользователь авторизован
                await self.open_chatgpt()
                if await self._is_user_authenticated():
                    self.auth_status["status"] = "completed"
                    await self.save_session_cookies()
                    print("✅ Пользователь уже аутентифицирован, сессия сохранена")
                    return True
                else:
                    print("❌ Пользователь не авторизован, но кнопка Log In не найдена")
                    return False

            # Вводим email
            if not await self._provide_email():
                print("❌ Не удалось ввести email")
                return False

            # Вводим пароль
            if not await self._provide_password():
                print("❌ Не удалось ввести пароль")
                return False

            # Ждем завершения аутентификации и проверяем результат
            await asyncio.sleep(5)  # Даем больше времени для обработки

            # Проверяем, появилось ли поле для кода подтверждения
            code_required = await self._check_if_code_required()

            if code_required:
                print("📧 Требуется код подтверждения с почты")
                print("⏳ Ожидаем код через API эндпоинт /auth/code")
                self.auth_status["status"] = "waiting_code"
                return True
            else:
                # Если код не требуется, авторизация завершена
                self.auth_status["status"] = "completed"
                print("✅ Авторизация завершена успешно!")

                # Ждем 2.5 секунды для завершения навигации после авторизации
                print("⏳ Ждем завершения навигации после авторизации...")
                await asyncio.sleep(2.5)

                # Сохраняем сессию после успешной авторизации
                await self.save_session_cookies()
                print("✅ Сессия сохранена после успешной авторизации")
                return True

        except Exception as e:
            print(f"❌ Ошибка при авторизации: {e}")
            return False

    async def _check_if_code_required(self):
        """Проверяет, требуется ли ввод кода подтверждения"""
        if not self.page:
            return False

        try:
            # Проверяем наличие поля для ввода кода
            verification_selectors = [
                "input[type='text'][placeholder*='Code']",
                "input[type='text'][placeholder*='код']",
                "input[name='code']",
                "input[data-testid*='code']",
                "input[placeholder*='Enter code']",
                "input[placeholder*='Введите код']",
            ]

            for selector in verification_selectors:
                try:
                    code_input = await self.page.wait_for_selector(
                        selector, timeout=3000
                    )
                    if code_input:
                        print(f"✅ Найдено поле для кода подтверждения: {selector}")
                        return True
                except Exception:
                    continue

            return False

        except Exception as e:
            print(f"ℹ️ Ошибка при проверке кода подтверждения: {e}")
            return False

    async def _is_user_authenticated(self):
        """Проверяет, действительно ли пользователь авторизован в ChatGPT"""
        if not self.page:
            return False

        try:
            # Сначала проверяем наличие ошибок аутентификации
            if await self._check_auth_errors():
                print("❌ Обнаружены ошибки аутентификации")
                return False

            # Проверяем URL - после авторизации обычно остается на chatgpt.com
            current_url = self.page.url
            if "chatgpt.com" in current_url and "auth" not in current_url:
                print("✅ URL указывает на успешную авторизацию")
                return True

            # Проверяем наличие индикаторов НЕавторизованного состояния
            unauth_indicators = [
                "button:has-text('Log in')",
                "button:has-text('Войти')",
                "input[type='password']",
                "input[type='email']",
                "button:has-text('Sign up')",
                "button:has-text('Зарегистрироваться')",
                "a:has-text('Log in')",
                "a:has-text('Войти')",
            ]

            for selector in unauth_indicators:
                try:
                    element = await self.page.wait_for_selector(selector, timeout=1000)
                    if element and await element.is_visible():
                        print(
                            f"❌ Найден индикатор неавторизованного состояния: {selector}"
                        )
                        return False
                except Exception:
                    continue

            # Если не нашли индикаторы неавторизации, проверяем наличие индикаторов авторизации
            auth_indicators = [
                "[data-testid*='send-button']",
                "[contenteditable='true']",
                "textarea[placeholder*='Ask']",
                "textarea[placeholder*='Message']",
                ".markdown",  # Сообщения чата
                ".prose",  # Сообщения чата
            ]

            for selector in auth_indicators:
                try:
                    element = await self.page.wait_for_selector(selector, timeout=1000)
                    if element and await element.is_visible():
                        print(
                            f"✅ Найден индикатор авторизованного состояния: {selector}"
                        )
                        return True
                except Exception:
                    continue

            print("❌ Пользователь не авторизован")
            return False

        except Exception as e:
            print(f"ℹ️ Ошибка при проверке авторизации: {e}")
            return False

    async def _check_auth_errors(self):
        """Проверяет наличие сообщений об ошибках аутентификации"""
        if not self.page:
            return False

        try:
            # Селекторы для сообщений об ошибках
            error_selectors = [
                "[data-testid*='error']",
                "[class*='error']",
                "[role='alert']",
                "[aria-live='assertive']",
                "div:has-text('Invalid password')",
                "div:has-text('Wrong password')",
                "div:has-text('Incorrect password')",
                "div:has-text('Invalid email')",
                "div:has-text('Wrong email')",
                "div:has-text('Account locked')",
                "div:has-text('Too many attempts')",
                "div:has-text('Something went wrong')",
                "div:has-text('Произошла ошибка')",
                "div:has-text('Неверный пароль')",
                "div:has-text('Неверный email')",
                "div:has-text('Аккаунт заблокирован')",
                "div:has-text('Слишком много попыток')",
            ]

            for selector in error_selectors:
                try:
                    error_element = await self.page.wait_for_selector(
                        selector, timeout=1000
                    )
                    if error_element and await error_element.is_visible():
                        error_text = await error_element.text_content()
                        print(f"❌ Обнаружена ошибка аутентификации: {error_text}")
                        return True
                except Exception:
                    continue

            return False

        except Exception as e:
            print(f"ℹ️ Ошибка при проверке ошибок аутентификации: {e}")
            return False

    async def send_and_get_answer(self, prompt: str) -> str:
        """Отправляет запрос и получает ответ"""
        if not self.page:
            return "Ошибка: браузер не инициализирован"

        try:
            # Очищаем предыдущий ответ перед отправкой нового запроса
            await self._clear_previous_response()

            # Находим поле ввода
            input_element = await self._find_input_element()
            if not input_element:
                return "Ошибка: не найдено поле ввода"

            # Быстрая очистка и ввод
            await input_element.click()
            await input_element.fill("")
            await input_element.type(prompt, delay=10)  # Минимальная задержка

            # Отправка
            await input_element.press("Enter")
            print("Запрос отправлен, ожидаем ответ...")

            # ДОБАВЛЯЕМ ЗАДЕРЖКУ 5 СЕКУНД после отправки запроса
            print("Ждем 5 секунд перед началом проверки ответа...")
            await asyncio.sleep(5)

            # Ждем завершения генерации
            answer = await self._wait_for_response_complete()
            return answer

        except Exception as e:
            print(f"Ошибка при отправке запроса: {e}")
            return f"Ошибка: {str(e)}"

    async def _clear_previous_response(self):
        """Очищает область с предыдущим ответом для надежности"""
        if not self.page:
            return "Page object is not initialized"

        try:
            # Прокручиваем к низу чтобы видеть поле ввода
            await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(0.1)
        except Exception:
            pass

    async def _find_input_element(self):
        """Находит поле ввода сообщения"""
        input_selectors = [
            "[contenteditable='true']",  # Основной селектор для ChatGPT
            "textarea",  # Альтернативный селектор
            "[data-testid='send-button']",  # Кнопка отправки (рядом с полем ввода)
            "[placeholder*='Ask']",
            "[placeholder*='Message']",
            "input[type='text']",  # Резервный селектор
        ]

        if not self.page:
            print("❌ Page object is not initialized")
            return None

        for selector in input_selectors:
            try:
                element = await self.page.wait_for_selector(selector, timeout=1000)
                if element:
                    print(f"✅ Найдено поле ввода с селектором: {selector}")

                    # Проверяем, что элемент действительно доступен для ввода
                    is_editable = await element.is_enabled()
                    is_visible = await element.is_visible()

                    if is_editable and is_visible:
                        print(f"✅ Поле ввода доступно и видимо: {selector}")
                        return element
                    else:
                        print(f"⚠️ Поле ввода найдено, но недоступно: {selector}")
                        continue
            except Exception as e:
                print(f"⚠️ Не удалось найти поле ввода с селектором {selector}: {e}")
                continue

        print("❌ Не удалось найти доступное поле ввода")
        return None

    async def _wait_for_response_complete(self):
        """Ждет окончания генерации ответа и возвращает текст"""
        import time

        if not self.page:
            return "Ошибка: браузер не инициализирован"

        max_wait_time = 300  # Увеличил до 5 минут для длинных ответов
        start_time = time.time()
        last_answer = ""
        stable_count = 0  # Счетчик стабильных проверок
        required_stable = 4  # Увеличил до 4 стабильных проверок подряд
        max_stable_time = 10  # Максимальное время стабильности в секундах
        last_change_time = time.time()

        print("Ожидаем завершения генерации ответа...")

        while time.time() - start_time < max_wait_time:
            try:
                # Получаем текущий текст ответа
                current_answer = await self._get_latest_assistant_message()

                if current_answer and current_answer != last_answer:
                    # Текст изменился - генерация продолжается
                    last_answer = current_answer
                    stable_count = 0
                    last_change_time = time.time()
                    print(f"Получена часть ответа ({len(current_answer)} символов)")
                elif current_answer and current_answer == last_answer:
                    # Текст стабилен - увеличиваем счетчик
                    stable_count += 1
                    print(f"Ответ стабилен ({stable_count}/{required_stable})")

                    # Если текст стабилен в течение нескольких проверок - считаем завершенным
                    if stable_count >= required_stable:
                        print("Генерация ответа завершена!")
                        return current_answer
                else:
                    # Ответ еще не начался или не найден
                    stable_count = 0

                # Проверяем индикаторы typing как дополнительный сигнал
                is_typing = await self._is_chatgpt_typing()
                if not is_typing and current_answer:
                    # Нет индикатора typing + есть ответ
                    current_time = time.time()
                    time_since_last_change = current_time - last_change_time

                    # Если ответ стабилен более 10 секунд и нет typing - считаем завершенным
                    if time_since_last_change >= max_stable_time:
                        print(
                            f"Ответ стабилен {time_since_last_change:.1f} секунд, typing отсутствует - ответ готов!"
                        )
                        return current_answer

                    # Если ответ стабилен и нет typing, увеличиваем счетчик быстрее
                    if stable_count >= 2:
                        stable_count += 1
                        print(
                            f"Ускоренная проверка: стабильность {stable_count}/{required_stable}"
                        )
                else:
                    # Есть typing - сбрасываем счетчик стабильности
                    if is_typing:
                        stable_count = 0
                        print("Обнаружен typing - генерация продолжается")

                # Увеличиваем интервал проверки в зависимости от состояния
                if not current_answer:
                    # Ответ еще не начался - проверяем реже
                    await asyncio.sleep(1.0)
                elif stable_count > 0:
                    # Ответ стабилен - проверяем реже
                    await asyncio.sleep(1.0)
                else:
                    # Активная генерация - проверяем чаще
                    await asyncio.sleep(0.5)

            except Exception as e:
                print(f"Ошибка при ожидании ответа: {e}")
                await asyncio.sleep(1.0)

        # Если вышли по таймауту, возвращаем последний найденный ответ
        print(f"⚠️ Достигнут таймаут ожидания ответа ({max_wait_time} секунд)")
        return last_answer if last_answer else "Таймаут ожидания ответа"

    async def _get_latest_assistant_message(self):
        """Получает последнее сообщение ассистента"""
        if not self.page:
            return ""

        try:
            # Более надежные селекторы для сообщений ассистента
            assistant_selectors = [
                '[data-message-author-role="assistant"]',
                '[data-testid*="conversation-turn"]:last-child [data-message-author-role="assistant"]',
                '.group:has([data-message-author-role="assistant"])',
                '[data-testid*="conversation-turn"]:last-child',
                ".markdown",
                ".prose",
            ]

            for selector in assistant_selectors:
                try:
                    messages = await self.page.query_selector_all(selector)
                    if messages:
                        last_message = messages[-1]

                        # Пробуем несколько способов извлечения текста
                        text_content = await last_message.text_content()
                        if text_content and text_content.strip():
                            # Очищаем текст от лишних пробелов и переносов
                            cleaned_text = " ".join(text_content.strip().split())
                            return cleaned_text

                        # Если text_content не работает, пробуем innerText
                        inner_text = await last_message.evaluate(
                            "element => element.innerText"
                        )
                        if inner_text and inner_text.strip():
                            cleaned_text = " ".join(inner_text.strip().split())
                            return cleaned_text

                except Exception:
                    continue

            # Если стандартные методы не работают, пробуем получить весь контент страницы
            try:
                # Ищем любой контент, который может быть ответом
                content_selectors = [
                    ".markdown",
                    ".prose",
                    '[class*="message"]',
                    '[class*="content"]',
                    '[class*="response"]',
                ]

                for selector in content_selectors:
                    elements = await self.page.query_selector_all(selector)
                    if elements:
                        # Берем последний элемент, который скорее всего содержит ответ
                        last_element = elements[-1]
                        text_content = await last_element.text_content()
                        if (
                            text_content and len(text_content) > 100
                        ):  # Минимум 100 символов
                            cleaned_text = " ".join(text_content.strip().split())
                            return cleaned_text
            except Exception:
                pass

            return ""
        except Exception as e:
            print(f"Ошибка при получении сообщения ассистента: {e}")
            return ""

    async def _is_chatgpt_typing(self):
        """Проверяет, показывает ли ChatGPT индикатор набора текста"""
        if not self.page:
            return False

        try:
            # Селекторы индикаторов typing
            typing_selectors = [
                '[data-testid*="typing"]',
                ".typing-indicator",
                '[class*="typing"]',
                '[aria-label*="typing"]',
                '[data-testid*="stop-button"]',  # Кнопка остановки генерации
            ]

            for selector in typing_selectors:
                elements = await self.page.query_selector_all(selector)
                # Проверяем видимость элементов
                for element in elements:
                    if await element.is_visible():
                        return True

            return False
        except Exception:
            return False

    async def get_auth_status(self):
        """Возвращает статус аутентификации"""
        return self.auth_status

    async def save_session_cookies(self) -> bool:
        """Сохраняет cookies и состояние браузера в файл cookies.json"""
        if not self.context:
            print("❌ Контекст браузера не инициализирован")
            return False

        try:
            # Получаем cookies из контекста
            cookies = await self.context.cookies()

            # Получаем состояние страницы (URL и заголовок)
            page_state = {
                "url": self.page.url if self.page else "",
                "title": await self.page.title() if self.page else "",
            }

            # Сохраняем cookies и состояние в файл
            session_data = {
                "cookies": cookies,
                "page_state": page_state,
                "auth_status": self.auth_status,
                "timestamp": asyncio.get_event_loop().time(),
            }

            # Создаем директорию если не существует
            os.makedirs(os.path.dirname(COOKIES_PATH), exist_ok=True)

            with open(COOKIES_PATH, "w", encoding="utf-8") as f:
                json.dump(session_data, f, indent=2, ensure_ascii=False)

            print(f"✅ Сессия успешно сохранена в {COOKIES_PATH}")
            return True

        except Exception as e:
            print(f"❌ Ошибка при сохранении сессии: {e}")
            return False

    async def load_session_cookies(self) -> bool:
        """Загружает cookies и состояние браузера из файла cookies.json"""
        try:
            # Проверяем существование файла
            if not os.path.exists(COOKIES_PATH):
                print(f"ℹ️ Файл {COOKIES_PATH} не найден")
                return False

            # Загружаем данные из файла
            with open(COOKIES_PATH, "r", encoding="utf-8") as f:
                session_data = json.load(f)

            # Восстанавливаем статус аутентификации
            auth_status = session_data.get("auth_status", {})
            if auth_status:
                self.auth_status.update(auth_status)
                print(
                    f"✅ Восстановлен статус аутентификации: {auth_status.get('status', 'unknown')}"
                )

            # Восстанавливаем cookies только если контекст уже инициализирован
            if self.context:
                cookies = session_data.get("cookies", [])
                if cookies:
                    await self.context.add_cookies(cookies)
                    print(f"✅ Загружено {len(cookies)} cookies")

            print(f"✅ Сессия успешно загружена из {COOKIES_PATH}")
            return True

        except Exception as e:
            print(f"❌ Ошибка при загрузке сессии: {e}")
            return False

    async def is_session_valid(self) -> bool:
        """Проверяет валидность сохраненной сессии"""
        try:
            if not os.path.exists(COOKIES_PATH):
                return False

            # Загружаем данные сессии
            with open(COOKIES_PATH, "r", encoding="utf-8") as f:
                session_data = json.load(f)

            # Проверяем наличие необходимых данных
            cookies = session_data.get("cookies", [])
            auth_status = session_data.get("auth_status", {})

            if not cookies or not auth_status:
                return False

            # Проверяем статус аутентификации
            status = auth_status.get("status")
            if status != "completed":
                return False

            print("✅ Сессия валидна")
            return True

        except Exception:
            return False

    async def initialize_with_session(self) -> bool:
        """Инициализирует браузер с восстановлением сессии"""
        try:
            # Сначала проверяем наличие валидной сессии
            if await self.is_session_valid():
                print("🔄 Восстанавливаем сессию...")
                # Инициализируем браузер
                await self.initialize()

                # Загружаем cookies после инициализации
                await self.load_session_cookies()

                # Открываем ChatGPT с восстановленными cookies
                await self.open_chatgpt()
                print("✅ Сессия успешно восстановлена")
                return True
            else:
                # Если сессия невалидна или не найдена, выполняем полную инициализацию
                print(
                    "🔄 Сессия не найдена или невалидна, выполняем полную инициализацию браузера"
                )
                await self.initialize()
                await self.open_chatgpt()
                return False

        except Exception as e:
            print(f"❌ Ошибка при инициализации с сессией: {e}")
            # В случае ошибки выполняем полную инициализацию
            await self.initialize()
            await self.open_chatgpt()
            return False

    async def send_and_get_answer_with_reconnect(
        self, prompt: str, max_retries: int = 3
    ) -> str:
        """Отправляет запрос с автоматическим переподключением при ошибках"""
        for attempt in range(max_retries):
            try:
                print(f"🔄 Попытка {attempt + 1}/{max_retries}")

                # Пытаемся отправить запрос
                result = await self.send_and_get_answer(prompt)

                # Проверяем результат на ошибки
                if "Ошибка" not in result and "Таймаут" not in result:
                    # Возвращаем успешный результат без сохранения сессии
                    return result

                print(f"❌ Ошибка в ответе: {result}")

            except Exception as e:
                print(f"❌ Исключение при отправке запроса: {e}")

            # Если это не последняя попытка, перезапускаем браузер
            if attempt < max_retries - 1:
                print("🔄 Перезапускаем браузер...")
                await self.close()
                await self.initialize_with_session()
                await asyncio.sleep(2)  # Пауза перед следующей попыткой

        return "❌ Не удалось выполнить запрос после всех попыток"

    async def close(self):
        """Закрывает браузер и сохраняет сессию"""
        try:
            # Сохраняем сессию перед закрытием
            await self.save_session_cookies()
        except Exception as e:
            print(f"⚠️ Не удалось сохранить сессию при закрытии: {e}")

        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
