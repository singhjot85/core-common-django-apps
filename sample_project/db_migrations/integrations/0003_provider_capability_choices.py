from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0002_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="integration",
            name="integration_key",
            field=models.CharField(
                choices=[
                    ("twilio.sms", "Twilio - SMS"),
                    ("sendgrid.email", "SendGrid - Email"),
                    ("aws_ses.email", "AWS SES - Email"),
                    ("aws_sns.sms", "AWS SNS - SMS"),
                    ("razorpay.payment", "Razorpay - Payment"),
                    ("stripe.payment", "Stripe - Payment"),
                    ("google_maps.maps", "Google Maps - Maps"),
                    ("custom.other", "Custom - Other"),
                ],
                max_length=64,
                verbose_name="Integration Key",
            ),
        ),
    ]
