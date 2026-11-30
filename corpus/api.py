from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET

from . import glossary, payloads, search
from .models import Sample


def _json(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})


@require_GET
def search_view(request):
    return _json(search.run(request.GET))


def _sample(pk):
    try:
        return Sample.objects.select_related("place").prefetch_related("tags__category", "speakers").get(pk=pk)
    except Sample.DoesNotExist:
        raise Http404


@require_GET
def sample_view(request, pk):
    """Header only: no transcript text. The page then asks for one paragraph at a time."""
    tl = "en" if request.GET.get("title_lang") == "en" else "fr"
    return _json(payloads.sample_header(_sample(pk), tl))


@require_GET
def lines_view(request, pk):
    s = _sample(pk)
    starts = search.group_starts([pk]).get(pk, [])
    if not starts:
        return _json({"sample": pk, "group": 0, "groups": 0, "prev": None, "next": None, "lines": []})
    if request.GET.get("position", "").isdigit():
        g = search.group_of(starts, int(request.GET["position"]))
    else:
        g = int(request.GET["group"]) if request.GET.get("group", "").isdigit() else 0
    g = min(g, len(starts) - 1)
    qs = s.lines.filter(position__gte=starts[g])
    if g + 1 < len(starts):
        qs = qs.filter(position__lt=starts[g + 1])
    lines = [{"position": l.position, "fr": l.fr, "en": l.en, "t": l.t_seconds,
              "speaker": l.speaker.name if l.speaker_id else None, "para_break": l.para_break}
             for l in qs.select_related("speaker")]
    return _json({"sample": pk, "group": g, "groups": len(starts),
                  "prev": g - 1 if g else None, "next": g + 1 if g + 1 < len(starts) else None, "lines": lines})


@require_GET
def facets_view(request):
    return _json(payloads.facets())


@require_GET
def glossary_view(request):
    lang = "en" if request.GET.get("lang") == "en" else "fr"
    lim = int(request.GET["limit"]) if request.GET.get("limit", "").isdigit() else 6
    return _json(glossary.search(request.GET.get("q", ""), lang, min(lim, 50)))


@require_GET
def lookup_view(request):
    return _json(glossary.lookup(request.GET.get("word", "")))
