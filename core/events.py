"""Grupowanie zdjęć w wydarzenia: nowe zaczyna się po dłuższej przerwie."""
from datetime import datetime, timedelta


def _label(first, last):
    if first.date() == last.date():
        return first.strftime('%d.%m.%Y')
    return f"{first.strftime('%d.%m.%Y')} – {last.strftime('%d.%m.%Y')}"


def group_events(photos, gap_hours=24):
    dated = sorted(
        ((datetime.strptime(p['date_taken'], '%Y-%m-%d %H:%M:%S'), p)
         for p in photos if p.get('date_taken')),
        key=lambda pair: pair[0])
    groups = []
    for when, photo in dated:
        if not groups or when - groups[-1][-1][0] > timedelta(hours=gap_hours):
            groups.append([])
        groups[-1].append((when, photo))
    return [(_label(g[0][0], g[-1][0]), [p for _, p in g]) for g in groups]
