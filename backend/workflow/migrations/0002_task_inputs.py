from django.db import migrations, models


def freeze_inputs(apps, schema_editor):
    # Older runs only retained a reference to the workspace's test cases.
    task = apps.get_model("workflow", "Task")
    tasks = task.objects.using(schema_editor.connection.alias)
    batch = []
    for item in tasks.select_related("source").order_by("pk").iterator(chunk_size=256):
        item.path, item.cases = item.source.path, item.source.cases
        batch.append(item)
        if len(batch) == 256:
            tasks.bulk_update(batch, ["path", "cases"])
            batch.clear()
    if batch:
        tasks.bulk_update(batch, ["path", "cases"])


class Migration(migrations.Migration):
    dependencies = [("workflow", "0001_initial")]
    operations = [
        migrations.AddField("task", "path", models.CharField(max_length=100, null=True)),
        migrations.AddField("task", "cases", models.JSONField(null=True)),
        migrations.RunPython(freeze_inputs, migrations.RunPython.noop),
        migrations.AlterField("task", "path", models.CharField(max_length=100)),
        migrations.AlterField("task", "cases", models.JSONField()),
    ]
