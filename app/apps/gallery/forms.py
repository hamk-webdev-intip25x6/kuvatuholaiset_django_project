from django import forms
from django.core.exceptions import ValidationError as DjangoValidationError
from .models import Folder, Photo, Tag, validate_folder_name


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            if not data:
                return [single_file_clean(None, initial)] if self.required else []
            result = [single_file_clean(d, initial) for d in data]
        else:
            result = [single_file_clean(data, initial)] if data else (
                [single_file_clean(None, initial)] if self.required else []
            )
        return result


class PhotoUploadForm(forms.Form):
    files = MultipleFileField(
        required=True,
        error_messages={'required': 'No files provided for upload.'},
    )
    folder = forms.ModelChoiceField(queryset=Folder.objects.none(), required=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields['folder'].queryset = Folder.objects.filter(owner=user)


class FolderForm(forms.ModelForm):
    parent = forms.ModelChoiceField(
        queryset=Folder.objects.none(),
        required=False,
        empty_label='None (Top-level folder)',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    class Meta:
        model = Folder
        fields = ['name', 'parent']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'Folder name...',
                'autocomplete': 'off',
            })
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user is not None:
            qs = Folder.objects.filter(owner=user).order_by('name')
            if self.instance and self.instance.pk:
                qs = qs.exclude(id__in=self.instance.get_subtree_folder_ids())
            self.fields['parent'].queryset = qs
            if not self.instance.owner_id:
                self.instance.owner = user
        else:
            self.fields['parent'].queryset = Folder.objects.none()

    def clean_name(self):
        try:
            return validate_folder_name(self.cleaned_data.get('name'))
        except DjangoValidationError as exc:
            msg = exc.message_dict['name'][0] if hasattr(exc, 'message_dict') and 'name' in exc.message_dict else exc.messages[0]
            raise forms.ValidationError(msg)

    def clean_parent(self):
        parent = self.cleaned_data.get('parent')
        if parent is None:
            return None
        owner_id = self.user.id if self.user is not None else self.instance.owner_id
        if owner_id is not None and parent.owner_id != owner_id:
            raise forms.ValidationError('Parent and child folders must belong to the same user.')
        if self.instance and self.instance.pk and parent.id == self.instance.pk:
            raise forms.ValidationError('A folder cannot be its own parent.')
        return parent


class PhotoUpdateForm(forms.ModelForm):
    tags_string = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Add tags separated by comma...'})
    )

    class Meta:
        model = Photo
        fields = ['description', 'is_favourite']
        widgets = {
            'description': forms.Textarea(attrs={
                'class': 'form-textarea',
                'rows': 3,
                'placeholder': 'Add a description...'
            })
        }
