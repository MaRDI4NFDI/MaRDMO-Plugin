'''MaRDMO's own tables: the baseline of the MaRDI Portal items a project loaded (#241).

When MaRDMO fills in the page of a MaRDI Portal item (selected in a dropdown,
or filled in as a related item), it records the answers it wrote for that
page: the *baseline* (:mod:`MaRDMO.project.baseline`).  The export compares
it with the project's answers and the portal to tell what the user changed
(curating portal items, #241); the switch ``curate`` unlocks an item for that.
Copies of answers, not links to them: RDMO deletes and recreates answers.
'''
from django.db import models
from rdmo.projects.models import Project


class PortalItem(models.Model):
    '''A page of a project that MaRDMO filled from a MaRDI Portal item.'''

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='mardmo_portal_items')
    # The page: its section (e.g. "model") and index (its set_index), and the item it was filled from
    section = models.CharField(max_length=64)
    page = models.IntegerField()
    qid = models.CharField(max_length=32)
    # Curating this item on the MaRDI Portal is switched on (#241; off until the user switches it on)
    curate = models.BooleanField(default=False)
    recorded = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mardmo_portal_item'
        constraints = [models.UniqueConstraint(fields=['project', 'section', 'page'],
                                               name='mardmo_portal_item_page')]

    def __str__(self):
        return f'{self.section} {self.page}: {self.qid} (project {self.project_id})'


class BaselineAnswer(models.Model):
    '''An answer as MaRDMO wrote it for a :class:`PortalItem`'s page.'''

    item = models.ForeignKey(PortalItem, on_delete=models.CASCADE, related_name='answers')
    attribute = models.CharField(max_length=640)
    set_prefix = models.CharField(max_length=128, blank=True, default='')
    set_index = models.IntegerField(default=0)
    collection_index = models.IntegerField(default=0)
    text = models.TextField(blank=True, default='')
    option = models.CharField(max_length=640, blank=True, default='')
    external_id = models.CharField(max_length=256, blank=True, default='')

    class Meta:
        # No unique index over the place: attribute and prefix exceed MariaDB's key length (utf8mb4);
        # the baseline replaces a page's answers as a whole (MaRDMO.project.baseline)
        db_table = 'mardmo_baseline_answer'

    def __str__(self):
        return f'{self.attribute} [{self.set_prefix}|{self.set_index}|{self.collection_index}]'
