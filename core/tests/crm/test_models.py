import pytest
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from core.apps.crm import (
    get_customer_address_model,
    get_customer_email_model,
    get_customer_identification_model,
    get_customer_model,
    get_customer_phone_model,
    get_customer_preference_model,
    get_customer_preference_type_model,
)
from core.apps.crm.adapters import UserCustomerAdapter
from core.apps.crm.constants import (
    ContactTypeChoices,
    CustomerStatusChoices,
    CustomerTypeChoices,
    IdentityTypeChoices,
    PreferenceDataTypeChoices,
)
from core.apps.crm.factories import (
    CustomerAddressFactory,
    CustomerEmailFactory,
    CustomerFactory,
    CustomerIdentificationFactory,
    CustomerPhoneFactory,
    CustomerPreferenceFactory,
    CustomerPreferenceTypeFactory,
)
from core.apps.users import get_user_model
from core.apps.users.factories import UserFactory

User = get_user_model()
Customer = get_customer_model()
CustomerPhone = get_customer_phone_model()
CustomerEmail = get_customer_email_model()
CustomerAddress = get_customer_address_model()
CustomerIdentification = get_customer_identification_model()
CustomerPreferenceType = get_customer_preference_type_model()
CustomerPreference = get_customer_preference_model()


class TestCRMModelUnits:
    """In-memory unit tests for CRM and party model attributes."""

    def test_party_full_name_individual(self):
        """Test full_name formatting for individuals with suffix."""
        customer = Customer(
            first_name="John",
            middle_name="Robert",
            last_name="Doe",
            suffix="Jr.",
            customer_type=CustomerTypeChoices.INDIVIDUAL,
        )
        assert customer.full_name == "John Robert Doe Jr."

    def test_party_full_name_without_suffix(self):
        """Test full_name formatting for individuals without suffix."""
        customer = Customer(
            first_name="John",
            last_name="Doe",
            customer_type=CustomerTypeChoices.INDIVIDUAL,
        )
        assert customer.full_name == "John Doe"

    def test_party_full_name_business(self):
        """Test full_name fallback to business_name."""
        customer = Customer(
            business_name="Acme Corporation",
            customer_type=CustomerTypeChoices.BUSINESS,
        )
        assert customer.full_name == "Acme Corporation"

    def test_party_full_name_empty(self):
        """Test full_name when no name fields are provided."""
        customer = Customer()
        assert customer.full_name == ""

    def test_abstract_address_full_address(self):
        """Test full_address formatting from composite address fields."""
        address = CustomerAddress(
            address_line_1="123 Tech Street",
            address_line_2="Suite 400",
            landmark="Near Central Park",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            country="IN",
        )
        assert (
            address.full_address
            == "123 Tech Street, Suite 400, Near Central Park, Bengaluru, Karnataka, 560001, IN"
        )

    def test_preference_type_boolean_validation(self):
        """Test validation for boolean preference types."""
        pref_type = CustomerPreferenceType(
            code="newsletter",
            label="Subscribe to Newsletter",
            data_type=PreferenceDataTypeChoices.BOOLEAN,
            default_value=True,
        )
        pref_type.clean()

        invalid_pref_type = CustomerPreferenceType(
            code="invalid_bool",
            label="Invalid Bool",
            data_type=PreferenceDataTypeChoices.BOOLEAN,
            default_value="not-a-bool",
        )
        with pytest.raises(ValidationError):
            invalid_pref_type.clean()

    def test_preference_type_choices_validation(self):
        """Test validation for single/multi-choice preference types."""
        pref_type = CustomerPreferenceType(
            code="theme",
            label="UI Theme",
            data_type=PreferenceDataTypeChoices.CHOICES,
            values=["light", "dark", "system"],
            default_value="dark",
        )
        pref_type.clean()

        invalid_pref_type = CustomerPreferenceType(
            code="invalid_theme",
            label="Invalid Theme",
            data_type=PreferenceDataTypeChoices.CHOICES,
            values=["light", "dark"],
            default_value="neon",
        )
        with pytest.raises(ValidationError):
            invalid_pref_type.clean()

    def test_customer_preference_clean_validation(self):
        """Test clean validation on customer preference entries."""
        pref_type_bool = CustomerPreferenceType(
            code="promo_emails",
            label="Promotional Emails",
            data_type=PreferenceDataTypeChoices.BOOLEAN,
        )
        pref = CustomerPreference(preference_type=pref_type_bool, value="invalid")
        with pytest.raises(ValidationError):
            pref.clean()

        pref.value = True
        pref.clean()


@pytest.mark.django_db
class TestCRMModelsDB:
    """Database integration tests for CRM models and managers."""

    def test_customer_phone_primary_manager(self):
        """Test get_primary and set_primary on CustomerPhone manager."""
        customer = CustomerFactory(first_name="Alice", last_name="Smith")
        phone1 = CustomerPhoneFactory(
            customer=customer,
            phone="+919876543210",
            phone_type=ContactTypeChoices.PERSONAL,
            is_primary=True,
        )
        phone2 = CustomerPhoneFactory(
            customer=customer,
            phone="+919123456780",
            phone_type=ContactTypeChoices.WORK,
            is_primary=False,
        )

        assert CustomerPhone.objects.get_primary(customer) == phone1
        assert customer.primary_phone == phone1

        # Switch primary using manager
        CustomerPhone.objects.set_primary(phone2)
        phone1.refresh_from_db()
        phone2.refresh_from_db()

        assert phone2.is_primary is True
        assert phone1.is_primary is False
        assert CustomerPhone.objects.get_primary(customer) == phone2
        assert customer.primary_phone == phone2

    def test_customer_email_primary_manager(self):
        """Test get_primary and set_primary on CustomerEmail manager."""
        customer = CustomerFactory(first_name="Bob", last_name="Smith")
        email1 = CustomerEmailFactory(
            customer=customer,
            email="bob.primary@example.com",
            is_primary=True,
        )
        email2 = CustomerEmailFactory(
            customer=customer,
            email="bob.work@example.com",
            is_primary=False,
        )

        assert CustomerEmail.objects.get_primary(customer) == email1
        assert customer.primary_email == email1

        # Creating a 3rd email with is_primary=True automatically unsets previous
        email3 = CustomerEmailFactory(
            customer=customer,
            email="bob.new@example.com",
            is_primary=False,
        )
        CustomerEmail.objects.set_primary(email3)
        email1.refresh_from_db()
        email2.refresh_from_db()

        assert email3.is_primary is True
        assert email1.is_primary is False
        assert email2.is_primary is False
        assert CustomerEmail.objects.get_primary(customer) == email3

    def test_customer_address_primary_manager(self):
        """Test get_primary and set_primary on CustomerAddress manager."""
        customer = CustomerFactory(first_name="Charlie", last_name="Brown")
        addr1 = CustomerAddressFactory(
            customer=customer,
            address_line_1="Addr 1",
            is_primary=True,
        )
        addr2 = CustomerAddressFactory(
            customer=customer,
            address_line_1="Addr 2",
            is_primary=False,
        )

        assert CustomerAddress.objects.get_primary(customer) == addr1
        assert customer.primary_address == addr1

        CustomerAddress.objects.set_primary(addr2.id)
        addr1.refresh_from_db()
        addr2.refresh_from_db()

        assert addr2.is_primary is True
        assert addr1.is_primary is False
        assert CustomerAddress.objects.get_primary(customer) == addr2

    def test_customer_identification_gfk(self):
        """Test GenericForeignKey linking on CustomerIdentification."""
        customer = CustomerFactory(first_name="Diana", last_name="Prince")
        customer_ct = ContentType.objects.get_for_model(Customer)

        ident = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.AADHAAR,
            content_type=customer_ct,
            object_id=str(customer.pk),
            is_verified=True,
        )

        assert ident.attribute == customer
        assert str(ident) == f"Aadhaar Card: ({customer})"

    def test_customer_soft_delete(self):
        """Test soft deletion and exclusion from available_objects."""
        customer = CustomerFactory(first_name="Eve", last_name="Johnson")
        cust_id = customer.id

        assert Customer.available_objects.filter(id=cust_id).exists()

        customer.delete()

        assert not Customer.available_objects.filter(id=cust_id).exists()
        assert Customer.all_objects.filter(id=cust_id).exists()

        customer.refresh_from_db()
        assert customer.is_removed is True

    def test_customer_preference_db(self):
        """Test saving and retrieving CustomerPreference in database."""
        customer = CustomerFactory(first_name="Frank", last_name="Castle")
        pref_type = CustomerPreferenceTypeFactory(
            code="dark_mode",
            label="Dark Mode",
            data_type=PreferenceDataTypeChoices.BOOLEAN,
            default_value=False,
        )
        pref = CustomerPreferenceFactory(
            customer=customer,
            preference_type=pref_type,
            value=True,
        )
        assert pref.value is True
        assert customer.preferences.filter(preference_type=pref_type).first() == pref

    def test_user_customer_adapter_create_creates_customer_and_contacts(self):
        """Test UserCustomerAdapter.create provisioning customer, phone, and email."""
        user = UserFactory(
            username="johndoe_crm",
            first_name="John",
            last_name="Doe",
            email="johndoe.crm@example.com",
            phone_number="+919876543210",
        )

        adapter = UserCustomerAdapter()
        payload = adapter.create(
            user=user,
            email_verified=True,
            phone_verified=True,
        )

        customer = Customer.objects.get(user=user)
        assert payload == {
            "id": str(customer.id),
            "full_name": "John Doe",
            "customer_type": CustomerTypeChoices.INDIVIDUAL,
            "status": CustomerStatusChoices.ONBOARDING,
        }
        assert customer.first_name == "John"
        assert customer.last_name == "Doe"
        assert customer.customer_type == CustomerTypeChoices.INDIVIDUAL
        assert customer.status == CustomerStatusChoices.ONBOARDING
        assert customer.is_active is True

        # Check linked primary contacts
        primary_phone = customer.primary_phone
        assert primary_phone is not None
        assert str(primary_phone.phone) == "+919876543210"
        assert primary_phone.is_primary is True
        assert primary_phone.is_verified is True

        primary_email = customer.primary_email
        assert primary_email is not None
        assert primary_email.email == "johndoe.crm@example.com"
        assert primary_email.is_primary is True
        assert primary_email.is_verified is True

        # Subsequent call is idempotent
        same_payload = adapter.create(user=user)
        assert same_payload["id"] == str(customer.id)
        assert Customer.objects.filter(user=user).count() == 1
        assert customer.phones.count() == 1
        assert customer.emails.count() == 1

    def test_user_customer_adapter_set_preference_upserts_and_noops(self):
        """UserCustomerAdapter.set_preference upserts CustomerPreference and returns False when missing."""
        from core.apps.crm import (  # noqa: PLC0415
            get_customer_preference_model,
        )
        from core.apps.crm.constants import PreferenceDataTypeChoices  # noqa: PLC0415
        from core.apps.crm.factories import (  # noqa: PLC0415
            CustomerPreferenceTypeFactory,
        )

        CustomerPreference = get_customer_preference_model()
        adapter = UserCustomerAdapter()
        user_without_customer = UserFactory()
        assert adapter.set_preference(user_without_customer, "language", "es") is False

        user = UserFactory()
        customer = CustomerFactory(user=user)
        assert adapter.set_preference(user, "language", "es") is False

        pref_type = CustomerPreferenceTypeFactory(
            code="language",
            data_type=PreferenceDataTypeChoices.CHOICES,
            values=["en", "es", "fr"],
        )
        assert adapter.set_preference(user, "language", "es") is True
        assert (
            CustomerPreference.objects.get(
                customer=customer, preference_type=pref_type
            ).value
            == "es"
        )
        assert adapter.set_preference(user, "language", "fr") is True
        assert (
            CustomerPreference.objects.get(
                customer=customer, preference_type=pref_type
            ).value
            == "fr"
        )

    def test_customer_unique_primary_constraints_enforced(self):
        """Test UniqueConstraint prevents duplicate active primary records but allows after soft delete."""
        customer = CustomerFactory(first_name="Grace", last_name="Hopper")
        phone1 = CustomerPhoneFactory(
            customer=customer,
            phone="+919876543210",
            is_primary=True,
        )

        # Inserting a second active primary phone raises IntegrityError
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                CustomerPhoneFactory(
                    customer=customer,
                    phone="+919123456789",
                    is_primary=True,
                )

        # Soft delete the first primary phone
        phone1.delete()
        assert phone1.is_removed is True

        # Now creating another primary phone succeeds because is_removed=False
        phone2 = CustomerPhoneFactory(
            customer=customer,
            phone="+919123456789",
            is_primary=True,
        )
        assert phone2.is_primary is True
        assert CustomerPhone.objects.get_primary(customer) == phone2
        assert customer.primary_phone == phone2
        assert phone2.is_primary is True
        assert CustomerPhone.objects.get_primary(customer) == phone2
        assert customer.primary_phone == phone2
