'''``python manage.py mardmo_lock``: bring the projects of earlier versions up to date, once after updating.

- Answers whose question was replaced go to the new one
  (:func:`MaRDMO.project.moved.move_all`, #440): the QUDT IDs of quantities
  and quantity kinds.
- What the projects loaded from the MaRDI Portal is locked (#241).  MaRDMO
  0.9.0 marks it with RDMO's ``disabled``
  (:func:`MaRDMO.project.baseline.lock`), whenever a page's baseline changes;
  projects of earlier versions have baselines but no flags.

It can run again at any time; it changes only what is not up to date.  Import
the questionnaire of this MaRDMO version first.
'''
from django.core.management.base import BaseCommand
from rdmo.projects.models import Value

from MaRDMO.project.baseline import ATTRIBUTE, relock
from MaRDMO.project.moved import move_all, waiting


class Command(BaseCommand):
    help = ('Update the projects of earlier versions: move the answers of replaced questions, and mark the answers '
            'loaded from the MaRDI Portal as locked (RDMO\'s "disabled").')

    def handle(self, *args, **options):
        moved = move_all()
        if moved:
            self.stdout.write(f'{moved} answers moved to their new questions.')
        if left := waiting():
            self.stderr.write(f'{left} answers not moved: import the questionnaire of this MaRDMO version, then run '
                              'this command again.')
        projects = sorted(set(Value.objects.filter(attribute__uri=ATTRIBUTE, snapshot=None)
                              .values_list('project_id', flat=True)))
        for project_id in projects:
            relock(project_id)
        self.stdout.write(f'{len(projects)} projects with items from the MaRDI Portal checked.')
