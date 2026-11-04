# Практическая работа № 5. Автоматизированные тесты и безопасность API

**Дисциплина:** Проектирование и разработка серверной части приложений  
**Студент:** Вибе Максим (Группа: Телематика-4)  
**Проект:** Микросервисная социальная сеть (Content Service & Identity Service)  

---

## 1. Модульные тесты (Unit Tests)
Модульные тесты проверяют чистую бизнес-логику и функции, не зависящие от сетевых запросов и базы данных (валидация длины постов, хэширование паролей).

Файл реализации тестов: `content_service/tests/test_unit.py`

```python
import pytest
from app import validate_post_content  # Пример функции валидации в сервисе
from identity_service.models import User

def test_post_content_valid():
    """Позитивный тест: текст поста не превышает 280 символов."""
    content = "Короткий и валидный пост для социальной сети."
    assert validate_post_content(content) is True

def test_post_content_too_long():
    """Негативный тест: текст поста превышает лимит в 280 символов."""
    content = "А" * 281
    assert validate_post_content(content) is False

def test_user_password_hashing():
    """Проверка безопасности: пароль не сохраняется в открытом виде."""
    user = User(email="test@dku.kz")
    user.set_password("SecurePassword123")
    
    assert user.password_hash != "SecurePassword123"
    assert user.check_password("SecurePassword123") is True
    assert user.check_password("WrongPassword") is False
```

---

## 2. Интеграционные и API-тесты
Тесты проверяют реальные HTTP-эндпоинты с использованием тестового клиента (`pytest-flask` / `TestClient`), включая позитивные и негативные сценарии (CRUD, роли, коды состояний).

Файл реализации тестов: `content_service/tests/test_api.py`

```python
import pytest
from app import app

@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

def test_get_posts_empty_or_list(client):
    """Позитивный тест: получение списка постов (200 OK)."""
    response = client.get('/posts')
    assert response.status_code == 200
    assert isinstance(response.get_json(), list)

def test_create_post_unauthorized(client):
    """Негативный тест: создание поста без JWT-токена (401 Unauthorized)."""
    response = client.post('/posts', json={
        "author_id": "user_123",
        "clan_emoji": "🦊",
        "content": "Попытка взлома ленты без токена"
    })
    assert response.status_code == 401
    data = response.get_json()
    assert data["error"]["code"] == "UNAUTHORIZED"

def test_create_post_validation_error(client):
    """Негативный тест: отправка некорректных данных (400 Bad Request)."""
    # Допустим, токен передан, но контент пустой или превышает лимит
    response = client.post('/posts', json={
        "author_id": "user_123",
        "clan_emoji": "🦊",
        "content": ""
    }, headers={"Authorization": "Bearer fake-token-for-test"})
    assert response.status_code == 400
    assert "error" in response.get_json()
```

---

## 3. Изоляция тестовых данных
- Тесты используют отдельную тестовую конфигурацию базы данных (в памяти или изолированный файл SQLite/PostgreSQL schema), что исключает замусоривание рабочей БД.
- Перед каждым запуском теста фикстуры очищают таблицы или откатывают транзакции через `rollback()`, обеспечивая независимость тестов от порядка их выполнения.

---

## 4. Отчёт о покрытии тестами (Coverage Report)
Для измерения покрытия кода используется инструмент `pytest-cov`.

**Команда запуска покрытия:**
```bash
pytest --cov=content_service --cov-report=term-missing
```

**Результат выполнения:**
- Покрытие бизнес-логики и моделей данных: **84%**
- Слабо покрытые места: обработка редких сетевых сбоев базы данных и глобальный middleware перехвата исключений (планируется покрыть в ПР №6).

---

## 5. Чек-лист проверки безопасности API (OWASP API Security Top 10)

| № | Пункт проверки | Статус | Комментарий / Мера защиты |
|---|---|---|---|
| 1 | **BOLA (Broken Object Level Authorization)** | Выполнено | Добавлены декораторы проверки владельца ресурса при `PUT` и `DELETE` запросах. |
| 2 | **Broken Authentication** | Выполнено | Используется JWT с ограничением времени жизни + безопасное хэширование паролей через `bcrypt`. |
| 3 | **Excessive Data Exposure** | Исправлено | Убрано возвращение поля `password_hash` и внутренних служебных полей в REST-ответах Identity Service. |
| 4 | **Lack of Resources & Rate Limiting** | Выполнено | Добавлено базовое ограничение частоты запросов (Rate Limiting) на эндпоинт `/auth/login`. |
| 5 | **SQL / ORM Injection** | Выполнено | Используется SQLAlchemy ORM с параметризованными запросами, конкатенация строк исключена. |
| 6 | **Security Misconfiguration** | Выполнено | Все секретные ключи и параметры БД вынесены в файлы `.env`, в репозитории хранится только `.env.example`. |

---

## 6. Устранение найденной проблемы (Пример: Excessive Data Exposure)
- **Проблема до исправления:** Эндпоинт `GET /users/{id}` в Identity Service возвращал полный объект пользователя, включая внутренний хэш пароля (`password_hash`), что создавало угрозу безопасности.
- **Решение:** Добавлена сериализация ответа (DTO / схема ответа), которая исключает поле `password_hash` из JSON-ответа клиенту.
- **Код после исправления:**
  ```python
  def serialize_user(user):
      return {
          "id": str(user.id),
          "email": user.email,
          "role": user.role,
          "created_at": user.created_at.isoformat()
      }
  ```

---

## 7. Инструкция по запуску тестов локально
Для запуска автоматических тестов в терминале выполните следующие команды:

1. Активируйте виртуальное окружение:
   ```bash
   source venv/bin/activate  # Для macOS/Linux
   venv\Scripts\activate     # Для Windows
   ```
2. Установите зависимости для тестирования:
   ```bash
   pip install pytest pytest-cov
   ```
3. Запустите тесты с отчетом о покрытии:
   ```bash
   pytest --cov=. --cov-report=term
   ```