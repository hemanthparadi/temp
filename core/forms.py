from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import CitizenProfile, GovernmentDepartment, ServiceOffering


class PortalAuthenticationForm(AuthenticationForm):
    username = forms.CharField(widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "username"}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "current-password"}))


class CitizenProfileForm(forms.ModelForm):
    class Meta:
        model = CitizenProfile
        fields = ["national_id", "phone", "date_of_birth", "address"]
        widgets = {
            "national_id": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. CIV-2026-0001"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "placeholder": "Phone number"}),
            "date_of_birth": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Registered address"}),
        }


class ServiceApplicationForm(forms.Form):
    consent = forms.BooleanField(required=True, label="I consent to the listed departments sharing the minimum data needed to assess this request.")
    document = forms.FileField(
        required=False,
        help_text="PDF, JPG, PNG, or TIFF, maximum 10 MB",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png,.tif,.tiff"}),
    )
    additional_information = forms.CharField(
        required=False,
        max_length=1000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Optional information for the reviewing department"}),
    )

    def clean_document(self):
        document = self.cleaned_data.get("document")
        if not document:
            return document
        allowed_extensions = {"pdf", "jpg", "jpeg", "png", "tif", "tiff"}
        extension = document.name.rsplit(".", 1)[-1].lower() if "." in document.name else ""
        if extension not in allowed_extensions:
            raise forms.ValidationError("Upload a PDF, JPG, PNG, or TIFF document.")
        if document.size > 10 * 1024 * 1024:
            raise forms.ValidationError("Document size must not exceed 10 MB.")
        return document


class ServiceOfferingForm(forms.ModelForm):
    required_source_codes = forms.MultipleChoiceField(
        label="Departments whose records may be requested",
        required=True,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = ServiceOffering
        fields = ["name", "description"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. Housing Support Grant"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Describe what the citizen can request"}),
        }

    def __init__(self, *args, target_department, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_department = target_department
        departments = GovernmentDepartment.objects.filter(is_active=True).exclude(pk=target_department.pk)
        self.fields["required_source_codes"].choices = [(department.code, department.name) for department in departments]

    def clean_required_source_codes(self):
        codes = self.cleaned_data["required_source_codes"]
        available_codes = {code for code, _label in self.fields["required_source_codes"].choices}
        if not codes:
            raise forms.ValidationError("Select at least one source department.")
        if not set(codes).issubset(available_codes):
            raise forms.ValidationError("Select only active source departments other than your own.")
        return codes

    def save(self, commit=True):
        offering = super().save(commit=False)
        offering.target_department = self.target_department
        offering.required_source_codes = self.cleaned_data["required_source_codes"]
        if commit:
            offering.save()
        return offering