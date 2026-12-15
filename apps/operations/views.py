from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from clinicon_caresync.auth_utils import get_session_user, login_required
from clinicon_caresync.views import build_context, paginate_for_template, render_page, set_flash
from .catalog import AREAS, TABLES, allowed, cells, filtered, filters, forms_for, rows, tabs_for
from .forms import prepare
from .models import Notice
from .reports import report
from .workflows import CAPTIONS, PROMPTS, actions, advance, create


def describe(obj, user, tab, headings):
    values, state, note = cells(obj, tab)
    buttons = [
        (move, CAPTIONS[move], PROMPTS.get((type(obj), move)))
        for move in actions(obj, user) if tab != 'sent'
    ]
    return dict(id=obj.pk, values=list(zip(headings, values)), state=state, note=note, buttons=buttons,
                previous=getattr(obj, 'status', ''))


@login_required
@require_http_methods(['GET', 'POST'])
def workspace(request, area=None):
    user = get_session_user(request)
    sections = allowed(user)
    if area is None:
        return redirect('operation', area=sections[0])
    if area not in sections:
        raise Http404
    nav = [(key, *AREAS[key][:2]) for key in sections]
    title, icon, subtitle = AREAS[area]
    ctx = dict(nav=nav, area_key=area, heading=title, symbol=icon, subtitle=subtitle)
    if area == 'reports':
        result = report(request)
        if isinstance(result, HttpResponse):
            return result
        return render_page(request, 'dashboards/operations.html', build_context(request, **ctx, **result))

    tabs = tabs_for(area, user)
    tab = request.GET.get('tab', 'main')
    if tab not in tabs:
        raise Http404
    model = tabs[tab]
    qs = rows(model, user, tab)
    title, headings = TABLES[model]
    if tab == 'sent':
        title, headings = 'Sent', ['Message', 'To', 'Delivery']
    controls = forms_for(area, user)
    is_post = request.method == 'POST'
    action = request.POST.get('action') if is_post else None
    forms = [(key, name, prepare(cls, user, request.POST if action == key else None))
             for key, name, cls in controls]
    if is_post:
        form = next((f for key, _, f in forms if action == key), None)
        if action != 'step' and not form:
            raise Http404
        if action == 'step' or form.is_valid():
            try:
                with transaction.atomic():
                    if action == 'step':
                        advance(area, qs, user, request.POST)
                        message = 'Status updated.'
                    else:
                        item = create(area, action, form, user)
                        message = f'Token {item.number:03d} issued.' if area == 'reception' else 'Saved successfully.'
            except IntegrityError:
                ctx['problem'] = 'This entry conflicts with an existing record or active assignment. Refresh and check the list.'
            except ValidationError as exc:
                ctx['problem'] = ' '.join(exc.messages)
            else:
                set_flash(request, 'success', message)
                if action == 'step':
                    return redirect(request.get_full_path())
                target = {'notifications': 'sent', 'ambulance': 'fleet' if action == 'create' else 'main'}
                return redirect(request.path + '?tab=' + target.get(area, 'main'))

    states = filters(model)
    if model is Notice and tab != 'sent':
        states.remove('scheduled')
    default = {'reception': 'today', 'emergency': 'active', 'nursing': 'active'}.get(area, 'all')
    state = request.GET.get('state', default)
    if state not in states:
        state = 'all'
    term = request.GET.get('q', '').strip()[:100]
    result = filtered(qs, term, state)
    page, pages = paginate_for_template(result, request, 'page', per_page=12, anchor='register')
    entries = [describe(obj, user, tab, headings) for obj in page]
    metrics = [('All', qs.count())] + [(name.title(), filtered(qs, '', name).count()) for name in states[:3]]
    tab_links = [(key, 'Sent' if key == 'sent' else TABLES[cls][0]) for key, cls in tabs.items()]
    ctx.update(entries=entries, pages=pages, total=page.paginator.count, metrics=metrics,
               controls=forms, tabs=tab_links, tab=tab, headings=headings, table_title=title,
               states=states, state=state, term=term, today=timezone.localdate())
    return render_page(request, 'dashboards/operations.html', build_context(request, **ctx))

