from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("projects", "0009_projectstatussetting_riskfeedback")]
    operations = [
        migrations.AddField(model_name="workitem", name="completed_at", field=models.DateTimeField(blank=True, editable=False, null=True)),
        migrations.AddField(model_name="workitem", name="completed_due_date", field=models.DateField(blank=True, editable=False, null=True)),
    ]
