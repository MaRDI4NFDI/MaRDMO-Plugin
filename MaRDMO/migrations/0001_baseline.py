# The baseline of the MaRDI Portal items a project loaded (#241)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        # The first migration with projects: MaRDMO works with several RDMO versions
        ('projects', '0001_initial_after_reset'),
    ]

    operations = [
        migrations.CreateModel(
            name='PortalItem',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('section', models.CharField(max_length=64)),
                ('page', models.IntegerField()),
                ('qid', models.CharField(max_length=32)),
                ('curate', models.BooleanField(default=False)),
                ('recorded', models.DateTimeField(auto_now=True)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mardmo_portal_items', to='projects.project')),
            ],
            options={
                'db_table': 'mardmo_portal_item',
            },
        ),
        migrations.CreateModel(
            name='BaselineAnswer',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('attribute', models.CharField(max_length=640)),
                ('set_prefix', models.CharField(blank=True, default='', max_length=128)),
                ('set_index', models.IntegerField(default=0)),
                ('collection_index', models.IntegerField(default=0)),
                ('text', models.TextField(blank=True, default='')),
                ('option', models.CharField(blank=True, default='', max_length=640)),
                ('external_id', models.CharField(blank=True, default='', max_length=256)),
                ('item', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='answers', to='MaRDMO.portalitem')),
            ],
            options={
                'db_table': 'mardmo_baseline_answer',
            },
        ),
        migrations.AddConstraint(
            model_name='portalitem',
            constraint=models.UniqueConstraint(fields=('project', 'section', 'page'), name='mardmo_portal_item_page'),
        ),
    ]
