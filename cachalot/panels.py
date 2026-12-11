from collections import defaultdict
from datetime import datetime

from debug_toolbar.panels import Panel
from django.apps import apps
from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django.utils.timesince import timesince

from .cache import cachalot_caches
from .settings import cachalot_settings


class CachalotPanel(Panel):
    title = 'Cachalot'
    template = 'cachalot/panel.html'

    def __init__(self, *args, **kwargs):
        self.last_invalidation = None
        self._initial_cachalot_enabled = cachalot_settings.CACHALOT_ENABLED
        super(CachalotPanel, self).__init__(*args, **kwargs)

    @property
    def enabled(self):
        if getattr(self, 'from_store', False):
            return super(CachalotPanel, self).enabled
        enabled = super(CachalotPanel, self).enabled
        request = getattr(self.toolbar, 'request', None)
        cookie_value = (request.COOKIES.get('djdt' + self.panel_id)
                        if request is not None else None)
        if cookie_value is None:
            enabled = enabled and self._initial_cachalot_enabled
        if enabled:
            self.enable_instrumentation()
        else:
            self.disable_instrumentation()
        return enabled

    def enable_instrumentation(self):
        if not cachalot_settings.CACHALOT_ENABLED:
            settings.CACHALOT_ENABLED = True
            cachalot_settings.reload()

    def disable_instrumentation(self):
        if cachalot_settings.CACHALOT_ENABLED:
            settings.CACHALOT_ENABLED = False
            cachalot_settings.reload()

    def process_request(self, request):
        self.collect_invalidations()
        return super(CachalotPanel, self).process_request(request)

    def collect_invalidations(self):
        models = apps.get_models()
        data = defaultdict(list)
        cache = cachalot_caches.get_cache()
        for db_alias in settings.DATABASES:
            get_table_cache_key = cachalot_settings.CACHALOT_TABLE_KEYGEN
            model_cache_keys = {
                get_table_cache_key(db_alias, model._meta.db_table): model
                for model in models}
            for cache_key, timestamp in cache.get_many(
                    model_cache_keys.keys()).items():
                invalidation = datetime.fromtimestamp(timestamp)
                model = model_cache_keys[cache_key]
                data[db_alias].append(
                    (model._meta.app_label, model.__name__, timesince(invalidation)))
                if self.last_invalidation is None \
                        or invalidation > self.last_invalidation:
                    self.last_invalidation = invalidation
            data[db_alias].sort(key=lambda row: row[2], reverse=True)
        self.record_stats({'invalidations_per_db': list(data.items())})

    @property
    def nav_subtitle(self):
        if self.enabled and self.last_invalidation is not None:
            return (_('Last invalidation: %s')
                    % timesince(self.last_invalidation))
        return ''
