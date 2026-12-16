import uuid

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase


class UserModelTests(TestCase):
    def setUp(self):
        self.User = get_user_model()

    def test_user_can_be_created_with_email(self):
        user = self.User.objects.create_user(
            email="customer@example.com",
            password="SecureTestPassword123!",
        )

        self.assertEqual(user.email, "customer@example.com")
        self.assertTrue(self.User.objects.filter(pk=user.pk).exists())

    def test_email_is_normalized(self):
        user = self.User.objects.create_user(
            email="  CUSTOMER@EXAMPLE.COM  ",
            password="SecureTestPassword123!",
        )

        self.assertEqual(user.email, "customer@example.com")

    def test_email_is_unique_case_insensitively(self):
        self.User.objects.create_user(
            email="customer@example.com",
            password="SecureTestPassword123!",
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.User.objects.create_user(
                email="CUSTOMER@EXAMPLE.COM",
                password="AnotherSecurePassword123!",
            )

    def test_password_is_hashed(self):
        raw_password = "SecureTestPassword123!"

        user = self.User.objects.create_user(
            email="customer@example.com",
            password=raw_password,
        )

        self.assertNotEqual(user.password, raw_password)
        self.assertTrue(user.check_password(raw_password))

    def test_user_without_password_has_unusable_password(self):
        user = self.User.objects.create_user(
            email="customer@example.com",
        )

        self.assertFalse(user.has_usable_password())

    def test_empty_password_is_rejected(self):
        with self.assertRaises(ValueError):
            self.User.objects.create_user(
                email="customer@example.com",
                password="",
            )

    def test_whitespace_only_email_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "valid email address"):
            self.User.objects.create_user(
                email="   ",
                password="ValidPassword123!",
            )

    def test_user_uses_uuid_primary_key(self):
        user = self.User.objects.create_user(
            email="customer@example.com",
            password="SecureTestPassword123!",
        )

        self.assertIsInstance(user.pk, uuid.UUID)

    def test_superuser_is_created_with_required_permissions(self):
        superuser = self.User.objects.create_superuser(
            email="admin@example.com",
            password="SecureAdminPassword123!",
        )

        self.assertTrue(superuser.is_staff)
        self.assertTrue(superuser.is_superuser)
        self.assertTrue(superuser.is_active)
        self.assertTrue(superuser.check_password("SecureAdminPassword123!"))

    def test_superuser_requires_staff_status(self):
        with self.assertRaises(ValueError):
            self.User.objects.create_superuser(
                email="admin@example.com",
                password="SecureAdminPassword123!",
                is_staff=False,
            )

    def test_superuser_requires_superuser_status(self):
        with self.assertRaises(ValueError):
            self.User.objects.create_superuser(
                email="admin@example.com",
                password="SecureAdminPassword123!",
                is_superuser=False,
            )

    def test_superuser_requires_password(self):
        with self.assertRaises(ValueError):
            self.User.objects.create_superuser(
                email="admin@example.com",
            )
