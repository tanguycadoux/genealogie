"""Le plan du graphe en réseau change de sens : l'année en cours est au centre, et plus
rien n'est épinglé. Les positions de l'ancien plan n'y ont plus leur place : elles sont
effacées, et le graphe les recalcule."""

from django.db import migrations


def forget_positions(apps, schema_editor):
    apps.get_model("layouts", "NetworkPosition").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ("layouts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forget_positions, migrations.RunPython.noop),
        migrations.RemoveField(model_name="networkposition", name="pinned"),
    ]
