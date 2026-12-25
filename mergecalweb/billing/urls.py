from django.urls import path

from mergecalweb.billing.views import AddCardView
from mergecalweb.billing.views import ManageBillingView
from mergecalweb.billing.views import checkout_session_success
from mergecalweb.billing.views import choose_plan

app_name = "billing"

urlpatterns = [
    path("manage-billing/", ManageBillingView.as_view(), name="manage_billing"),
    path("add-card/", AddCardView.as_view(), name="add_card"),
    path("choose-plan/", choose_plan, name="choose_plan"),
    path(
        "success/",
        checkout_session_success,
        name="checkout_session_success",
    ),
]
