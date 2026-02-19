# Payroll/management/commands/seed_tax_reliefs.py

from django.core.management.base import BaseCommand
from django.utils import timezone
from decimal import Decimal
from Payroll.models import AutomaticTaxRelief, TaxReliefType


class Command(BaseCommand):
    help = 'Populate initial tax relief types based on GRA 2024/2025 guidelines'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.SUCCESS('Seeding tax relief data...'))

        # Personal Relief (Automatic)
        personal_relief, created = AutomaticTaxRelief.objects.get_or_create(
            name='Personal Relief',
            defaults={
                'description': 'Automatic tax relief applied to all employees (GRA standard)',
                'monthly_amount': Decimal('365.00'),
                'annual_amount': Decimal('4380.00'),
                'is_active': True,
                'effective_from': timezone.now().date(),
            }
        )

        if created:
            self.stdout.write(self.style.SUCCESS('✅ Created: Personal Relief'))
        else:
            self.stdout.write(self.style.WARNING('⚠️  Already exists: Personal Relief'))

        # Application-Based Reliefs
        reliefs_data = [
            {
                'name': 'Marriage/Responsibility Relief',
                'category': 'marriage',
                'description': 'For a married person supporting their spouse and child(ren). Only one spouse can claim.',
                'is_percentage_based': False,
                'percentage_rate': None,
                'max_monthly_amount': Decimal('100.00'),
                'max_annual_amount': Decimal('1200.00'),
                'required_documents': 'Marriage Certificate\nSpouse\'s TIN (if employed)\nStatutory Declaration (if spouse not working)',
                'max_quantity': 1,
                'requires_gra_approval': False,
            },
            {
                'name': 'Child Education Relief',
                'category': 'children',
                'description': 'For a person paying for their child\'s education in a registered institution. Maximum of 3 children.',
                'is_percentage_based': False,
                'percentage_rate': None,
                'max_monthly_amount': Decimal('50.00'),
                'max_annual_amount': Decimal('600.00'),
                'required_documents': 'Child\'s Birth Certificate\nSchool Enrollment Letter\nSchool Fee Payment Receipts',
                'max_quantity': 3,
                'requires_gra_approval': False,
            },
            {
                'name': 'Old Age Relief',
                'category': 'old_age',
                'description': 'For employees who are 60 years or older.',
                'is_percentage_based': False,
                'percentage_rate': None,
                'max_monthly_amount': Decimal('125.00'),
                'max_annual_amount': Decimal('1500.00'),
                'required_documents': 'Birth Certificate or National ID Card\nProof of Age (Ghana Card showing date of birth)',
                'max_quantity': 1,
                'requires_gra_approval': False,
            },
            {
                'name': 'Aged Dependant Relative Relief',
                'category': 'aged_dependant',
                'description': 'For a person supporting a relative (other than their child) who is 60+ years old. Maximum of 2 dependants.',
                'is_percentage_based': False,
                'percentage_rate': None,
                'max_monthly_amount': Decimal('83.33'),
                'max_annual_amount': Decimal('1000.00'),
                'required_documents': 'Dependant\'s Birth Certificate or ID Card\nProof of Dependency (Affidavit/Statutory Declaration)\nProof of Relationship',
                'max_quantity': 2,
                'requires_gra_approval': False,
            },
            {
                'name': 'Disability Relief',
                'category': 'disability',
                'description': 'For a person with a certified disability. Relief is 25% of taxable income (calculated dynamically).',
                'is_percentage_based': True,
                'percentage_rate': Decimal('25.00'),
                'max_monthly_amount': Decimal('99999.99'),
                'max_annual_amount': Decimal('99999.99'),
                'required_documents': 'Medical Certificate from Registered Doctor\nDisability Certification\nGRA Disability Relief Approval (if required)',
                'max_quantity': 1,
                'requires_gra_approval': False,
            },
            {
                'name': 'Training/Professional Development Relief',
                'category': 'training',
                'description': 'For a person undergoing training to update their skills. Requires GRA pre-approval. Maximum GH₵ 2,000/year.',
                'is_percentage_based': False,
                'percentage_rate': None,
                'max_monthly_amount': Decimal('166.67'),
                'max_annual_amount': Decimal('2000.00'),
                'required_documents': 'GRA Pre-Approval Letter\nTraining/Course Enrollment Certificate\nPayment Receipts for Training Fees',
                'max_quantity': 1,
                'requires_gra_approval': True,
            },
        ]

        for relief_data in reliefs_data:
            relief, created = TaxReliefType.objects.get_or_create(
                category=relief_data['category'],
                defaults=relief_data
            )

            if created:
                self.stdout.write(self.style.SUCCESS(f'✅ Created: {relief.name}'))
            else:
                self.stdout.write(self.style.WARNING(f'⚠️  Already exists: {relief.name}'))

        self.stdout.write(self.style.SUCCESS('\n🎉 Tax relief seeding complete!'))
        self.stdout.write(self.style.SUCCESS('📊 Summary:'))
        self.stdout.write(self.style.SUCCESS(f'   - Automatic Reliefs: {AutomaticTaxRelief.objects.count()}'))
        self.stdout.write(self.style.SUCCESS(f'   - Application-Based Reliefs: {TaxReliefType.objects.count()}'))