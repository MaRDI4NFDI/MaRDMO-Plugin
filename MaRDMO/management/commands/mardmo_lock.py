'''``python manage.py mardmo_lock``: lock what the projects loaded from the MaRDI Portal (#241).

MaRDMO 0.9.0 marks the answers it loaded from the portal with RDMO's
``disabled`` (:func:`MaRDMO.project.baseline.lock`), whenever a page's
baseline changes.  Projects of earlier versions have baselines but no flags:
run this once after updating.  It can run again at any time; it changes only
flags that are wrong.
'''
from django.core.management.base import BaseCommand
from rdmo.projects.models import Value

from MaRDMO.project.baseline import ATTRIBUTE, relock


class Command(BaseCommand):
    help = 'Mark the answers the projects loaded from the MaRDI Portal as locked (RDMO\'s "disabled").'

    def handle(self, *args, **options):
        projects = sorted(set(Value.objects.filter(attribute__uri=ATTRIBUTE, snapshot=None)
                              .values_list('project_id', flat=True)))
        for project_id in projects:
            relock(project_id)
        self.stdout.write(f'{len(projects)} projects with items from the MaRDI Portal checked.')
