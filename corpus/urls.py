from django.urls import path

from . import api

urlpatterns = [
    path("search", api.search_view),
    path("facets", api.facets_view),
    path("samples/<int:pk>", api.sample_view),
    path("samples/<int:pk>/lines", api.lines_view),
    path("glossary", api.glossary_view),
    path("glossary/lookup", api.lookup_view),
]
