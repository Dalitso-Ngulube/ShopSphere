from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.accounts.models import Address, CustomerProfile
from apps.geo.models import District, Province


class CustomerProfileTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            email="customer@example.com",
            password="SecureTestPassword123!",
        )

    def test_customer_profile_can_be_created(self):
        profile = CustomerProfile.objects.create(
            user=self.user,
            first_name="John",
            last_name="Doe",
        )

        self.assertEqual(profile.user, self.user)
        self.assertEqual(self.user.profile, profile)

    def test_customer_profile_is_one_to_one(self):
        CustomerProfile.objects.create(user=self.user)

        with self.assertRaises(IntegrityError), transaction.atomic():
            CustomerProfile.objects.create(user=self.user)

    def test_customer_profile_has_timestamps(self):
        profile = CustomerProfile.objects.create(user=self.user)

        self.assertIsNotNone(profile.created_at)
        self.assertIsNotNone(profile.updated_at)

    def test_deleting_user_cascades_to_customer_profile(self):
        profile = CustomerProfile.objects.create(user=self.user)
        profile_id = profile.pk

        self.user.delete()

        self.assertFalse(CustomerProfile.objects.filter(pk=profile_id).exists())


class AddressTests(TestCase):
    def setUp(self):
        self.User = get_user_model()

        self.user = self.User.objects.create_user(
            email="customer@example.com",
            password="SecureTestPassword123!",
        )

        self.province = Province.objects.create(name="Lusaka")
        self.district = District.objects.create(
            province=self.province,
            name="Lusaka",
        )

    def create_address(self, **kwargs):
        defaults = {
            "user": self.user,
            "district": self.district,
            "label": "Home",
            "recipient_name": "John Doe",
            "locality": "Woodlands",
        }
        defaults.update(kwargs)

        return Address.objects.create(**defaults)

    def test_address_can_be_created(self):
        address = self.create_address()

        self.assertEqual(address.user, self.user)
        self.assertEqual(address.district, self.district)

    def test_address_has_timestamps(self):
        address = self.create_address()

        self.assertIsNotNone(address.created_at)
        self.assertIsNotNone(address.updated_at)

    def test_user_can_have_multiple_addresses(self):
        first = self.create_address(label="Home")
        second = self.create_address(label="Work")

        self.assertEqual(self.user.addresses.count(), 2)
        self.assertNotEqual(first.pk, second.pk)

    def test_user_can_have_only_one_active_default_address(self):
        self.create_address(is_default=True)

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_address(
                label="Work",
                is_default=True,
            )

    def test_archived_default_address_does_not_block_new_default(self):
        self.create_address(
            is_default=True,
            is_archived=True,
        )

        new_default = self.create_address(
            label="Work",
            is_default=True,
        )

        self.assertTrue(new_default.is_default)

    def test_different_users_can_have_default_addresses(self):
        another_user = self.User.objects.create_user(
            email="another@example.com",
            password="SecureTestPassword123!",
        )

        first = self.create_address(is_default=True)

        second = self.create_address(
            user=another_user,
            is_default=True,
        )

        self.assertTrue(first.is_default)
        self.assertTrue(second.is_default)

    def test_invalid_address_phone_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.create_address(contact_phone_e164="0971234567")

    def test_valid_address_phone_is_accepted(self):
        address = self.create_address(
            contact_phone_e164="+260971234567",
        )

        self.assertEqual(address.contact_phone_e164, "+260971234567")

    def test_empty_address_phone_is_allowed(self):
        address = self.create_address(contact_phone_e164="")

        self.assertEqual(address.contact_phone_e164, "")

    def test_deleting_user_cascades_to_addresses(self):
        address = self.create_address()
        address_id = address.pk

        self.user.delete()

        self.assertFalse(Address.objects.filter(pk=address_id).exists())

    def test_deleting_district_with_addresses_is_protected(self):
        self.create_address()

        with self.assertRaises(ProtectedError):
            self.district.delete()
