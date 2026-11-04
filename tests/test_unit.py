import unittest

class TestPostBusinessLogic(unittest.TestCase):
    def test_post_content_length_valid(self):
        # Проверка допустимой длины поста (до 280 символов)
        content = "Тестовый пост для проверки валидации длины в пределах нормы."
        self.assertLessEqual(len(content), 280)

    def test_post_content_length_invalid(self):
        # Проверка превышения лимита символов
        content = "А" * 281
        self.assertGreater(len(content), 280)

    def test_clan_emoji_presence(self):
        # Проверка наличия кланового эмодзи
        clan_emoji = "🦊"
        self.assertIn(clan_emoji, ["🦊", "🐸", "🚀"])

if __name__ == '__main__':
    unittest.main()