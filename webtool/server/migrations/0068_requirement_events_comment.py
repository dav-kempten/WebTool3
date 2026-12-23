import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Bedarf: Kommentar und die Art "Event".

    Von Hand auf den Bedarf gekürzt -- makemigrations schlägt daneben einen
    Rückstand an Änderungen anderer Modelle vor (BigAutoField, JSONField …).
    """

    dependencies = [
        ('server', '0067_interest'),
    ]

    operations = [
        migrations.AddField(
            model_name='requirement',
            name='comment',
            field=models.TextField(blank=True, default='', help_text='Hinweis zu diesem Bedarf. Steht in der Bedarfsanzeige darunter, sichtbar für alle Angemeldeten', verbose_name='Kommentar'),
        ),
        migrations.AlterField(
            model_name='requirement',
            name='kind',
            field=models.CharField(choices=[('instruction', 'Kurs'), ('tour', 'Tour'), ('event', 'Event'), ('youth', 'Jugend on Tour')], db_index=True, default='tour', help_text='Zählt der Bedarf Kurse, Touren oder Events?', max_length=11, verbose_name='Art'),
        ),
        migrations.AlterField(
            model_name='requirement',
            name='category',
            field=models.ForeignKey(help_text='Bei Kursen die Kategorie des Kursinhalts, bei Touren die Tourenkategorie, bei Events Event (EVT) oder Jugend Event (JEV)', on_delete=django.db.models.deletion.PROTECT, related_name='requirement_list', to='server.category', verbose_name='Kategorie'),
        ),
    ]
