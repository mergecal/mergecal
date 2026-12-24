import logging

from django.shortcuts import get_object_or_404
from django.views.generic import DetailView
from django.views.generic import ListView
from taggit.models import Tag

from mergecalweb.core.logging_events import LogEvent

from .models import BlogPost

# Get an instance of a logger
logger = logging.getLogger(__name__)


class BlogPostListView(ListView):
    model = BlogPost
    queryset = BlogPost.objects.filter(published=True)
    template_name = "blog/list.html"
    context_object_name = "blog_posts"
    paginate_by = 15  # that is all it takes to add pagination in a Class-Based View

    def get(self, request, *args, **kwargs):
        user = request.user
        logger.info(
            "Blog post list viewed",
            extra={
                "event": LogEvent.PAGE_VIEW,
                "view_type": "blog_post_list",
                "user_id": user.pk,
                "email": user.email if user.is_authenticated else None,
            },
        )
        return super().get(request, *args, **kwargs)


class BlogPostDetailView(DetailView):
    model = BlogPost
    queryset = BlogPost.objects.filter(published=True)
    template_name = "blog/detail.html"
    context_object_name = "blog_post"

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        blog_post = self.get_object()
        user = request.user
        logger.info(
            "Blog post viewed",
            extra={
                "event": LogEvent.PAGE_VIEW,
                "view_type": "blog_post_detail",
                "blog_post_slug": blog_post.slug,
                "blog_post_title": blog_post.title,
                "user_id": user.pk,
                "email": user.email if user.is_authenticated else None,
            },
        )
        return response


class BlogPostTagListView(ListView):
    model = BlogPost
    allow_empty = False
    template_name = "blog/list.html"  # You can reuse the list template
    context_object_name = "blog_posts"

    def get_queryset(self):
        self.tag = get_object_or_404(Tag, slug=self.kwargs["tag_slug"])
        return BlogPost.objects.published().filter(tags=self.tag)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["current_tag"] = self.tag
        return context
