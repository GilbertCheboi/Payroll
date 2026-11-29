from django.db import migrations


def backfill(apps, schema_editor):
    User = apps.get_model('users', 'User')
    Organization = apps.get_model('payroll', 'Organization')
    Membership = apps.get_model('payroll', 'OrganizationMembership')
    db = schema_editor.connection.alias
    roles = {'ADMIN', 'HR', 'EMPLOYEE', 'ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR', 'DEPARTMENT_MANAGER'}
    for user in User.objects.using(db).all().iterator():
        org_ids = set(user.organizations.using(db).values_list('pk', flat=True))
        org_ids.update(Organization.objects.using(db).filter(created_by_id=user.pk).values_list('pk', flat=True))
        if user.organization_id:
            org_ids.add(user.organization_id)
        for org_id in org_ids:
            Membership.objects.using(db).get_or_create(user_id=user.pk, organization_id=org_id, defaults={'roles': [user.role] if user.role in roles else ['EMPLOYEE'], 'active': user.is_active})


class Migration(migrations.Migration):
    dependencies = [('payroll', '0016_organizationinvitation_organizationpolicy_pushdevice_and_more'), ('users', '0005_alter_user_role')]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
