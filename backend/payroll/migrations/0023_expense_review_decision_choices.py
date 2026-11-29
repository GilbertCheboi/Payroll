from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('payroll', '0022_expense_cancellation')]
    operations = [
        migrations.AlterField(
            model_name='expensereview', name='decision',
            field=models.CharField(max_length=16, choices=[
                ('draft', 'Draft'), ('submitted', 'Submitted'),
                ('returned', 'Returned for correction'), ('rejected', 'Rejected'),
                ('approved', 'Approved'), ('reimbursed', 'Reimbursed'),
                ('cancelled', 'Cancelled'),
            ]),
        ),
    ]
