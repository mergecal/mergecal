from django.urls import path
from django.views.generic import RedirectView

from .views import BlogPostDetailView
from .views import BlogPostListView
from .views import BlogPostTagListView

app_name = "blog"

urlpatterns = [
    path("", BlogPostListView.as_view(), name="list"),
    path("<slug>", BlogPostDetailView.as_view(), name="detail"),
    path(
        "<slug>/",
        RedirectView.as_view(
            pattern_name="blog:detail",
            permanent=True,
            query_string=True,
        ),
    ),
    path("tag/<slug:tag_slug>/", BlogPostTagListView.as_view(), name="tag"),
]
