"""Private immutable submission evidence and staged decisions."""
from django.conf import settings
from django.db import models


class ExpenseRevision(models.Model):
    claim = models.ForeignKey('payroll.ExpenseClaim', on_delete=models.CASCADE, related_name='revisions')
    number = models.PositiveIntegerField()
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['claim', 'number'], name='unique_expense_revision')]


class ExpenseRevisionReceipt(models.Model):
    revision = models.ForeignKey(ExpenseRevision, on_delete=models.CASCADE, related_name='receipts')
    line_id_original = models.PositiveIntegerField()
    name = models.CharField(max_length=180)
    content_type = models.CharField(max_length=32)
    content = models.BinaryField(editable=False)


class ExpenseApproval(models.Model):
    revision = models.ForeignKey(ExpenseRevision, on_delete=models.CASCADE, related_name='approvals')
    stage_index = models.PositiveIntegerField()
    role = models.CharField(max_length=32)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    principal = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    delegation = models.ForeignKey('payroll.ApprovalDelegation', null=True, on_delete=models.PROTECT)
    decision = models.CharField(max_length=16)
    reason = models.TextField(blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['revision', 'stage_index'], name='unique_expense_stage_decision')]


class ExpenseDocument(models.Model):
    claim = models.ForeignKey('payroll.ExpenseClaim', on_delete=models.CASCADE, related_name='documents')
    kind = models.CharField(max_length=16, choices=[('supporting','Supporting'),('payment','Payment proof')])
    name = models.CharField(max_length=180)
    content_type = models.CharField(max_length=32)
    content = models.BinaryField(editable=False)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
