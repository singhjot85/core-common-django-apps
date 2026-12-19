"""
Public error codes for scheduling task validation.
"""

from core.libraries.swappable_settings import ErrorCodes, ErrorDefinition


class ERROR_CODES(ErrorCodes):
    """
    Report invalid task queuing inputs and unsupported guard modes.
    """

    SCH001 = ErrorDefinition(
        display_msg="Invalid task argument.",
        tech_msg="Task queueing received a value that is not a Celery task.",
    )

    SCH002 = ErrorDefinition(
        display_msg="Invalid task configuration.",
        tech_msg="Task queueing received an invalid TaskConfig instance.",
    )

    SCH003 = ErrorDefinition(
        display_msg="Task idempotency mode is unavailable.",
        tech_msg="Long-term and permanent task guards are not implemented.",
    )

    SCH004 = ErrorDefinition(
        display_msg="Invalid task options.",
        tech_msg="Task dispatch options or idempotency key are invalid.",
    )

    SCH005 = ErrorDefinition(
        display_msg="Task arguments cannot be queued.",
        tech_msg="Task arguments could not be serialized for idempotency.",
    )

    SCH006 = ErrorDefinition(
        display_msg="Task queue is temporarily unavailable.",
        tech_msg="The task idempotency cache did not accept or return a reservation.",
    )
