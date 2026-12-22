from core.apps.communications import models_abstract


class EmailLog(models_abstract.AbstractEmailLog):
    """Concrete EmailLog; no fields here. Add them to AbstractEmailLog."""

    class Meta(models_abstract.AbstractEmailLog.Meta):
        swappable = "COMMUNICATIONS_EMAIL_LOG_MODEL"


class EmailTemplate(models_abstract.AbstractEmailTemplate):
    """Concrete EmailTemplate; no fields here. Add them to AbstractEmailTemplate."""

    class Meta(models_abstract.AbstractEmailTemplate.Meta):
        swappable = "COMMUNICATIONS_EMAIL_TEMPLATE_MODEL"


class SMSLog(models_abstract.AbstractSMSLog):
    """Concrete SMSLog; no fields here. Add them to AbstractSMSLog."""

    class Meta(models_abstract.AbstractSMSLog.Meta):
        swappable = "COMMUNICATIONS_SMS_LOG_MODEL"


class SMSTemplate(models_abstract.AbstractSMSTemplate):
    """Concrete SMSTemplate; no fields here. Add them to AbstractSMSTemplate."""

    class Meta(models_abstract.AbstractSMSTemplate.Meta):
        swappable = "COMMUNICATIONS_SMS_TEMPLATE_MODEL"
