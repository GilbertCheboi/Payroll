from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('payroll', '0021_expense_stages_payroll_release')]
    operations = [migrations.AlterField(model_name='expenseclaim',name='status',field=models.CharField(max_length=16,default='draft',choices=[('draft','Draft'),('submitted','Submitted'),('returned','Returned for correction'),('rejected','Rejected'),('approved','Approved'),('reimbursed','Reimbursed'),('cancelled','Cancelled')]))]
