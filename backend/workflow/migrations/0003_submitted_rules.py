from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("workflow", "0002_task_inputs"),
    ]

    operations = [
        migrations.AddField(
            model_name="run",
            name="base_commit",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="task",
            name="proposal",
            field=models.TextField(blank=True),
        ),
    ]
