'''URL configuration for the MaRDMO plugin.

Registers the endpoints used for the background export and the preview.  Paths are
relative to the prefix under which the instance includes ``MaRDMO.urls`` in its
``config/urls.py`` (e.g. ``services/``); MaRDMO itself only refers to them by name.

- ``progress/<job_id>/``        — ``show_progress``: render the live progress page
- ``progress/<job_id>/status/`` — ``get_progress``: JSON progress for polling
- ``success/<job_id>/``         — ``show_success``: render the export result page
- ``tex-check/``                 — ``check_tex``: the portal's verdict on a formula typed into the interview (#190)
- ``import/<job_id>/``          — ``show_import_result``: the items an import could not fill in (#360)
- ``review/<project_id>/``      — ``show_review``: the pages whose imported answers need checking (#361)
- ``review/<project_id>/<section>/<page>/confirm/``, ``…/undo/`` — ``confirm_page``: confirm a page, or take it back
'''

from django.urls import path
from .documents import show_import_result
from .views import check_tex, confirm_page, get_progress, show_progress, show_review, show_success

urlpatterns = [
    path("progress/<str:job_id>/", show_progress, name="show_progress"),
    path("progress/<str:job_id>/status/", get_progress, name="get_progress"),
    path("success/<str:job_id>/", show_success, name="show_success"),
    path("tex-check/", check_tex, name="tex_check"),
    path("import/<str:job_id>/", show_import_result, name="show_import_result"),
    path("review/<int:project_id>/", show_review, name="mardmo_review"),
    path("review/<int:project_id>/<slug:section>/<int:page>/confirm/", confirm_page, name="mardmo_confirm_page"),
    path("review/<int:project_id>/<slug:section>/<int:page>/undo/", confirm_page, {"undo": True},
         name="mardmo_unconfirm_page"),
]
