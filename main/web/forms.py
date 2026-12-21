from django import forms
from main.core.models import Campaign, ConfigSnapshot


class SendMessageForm(forms.Form):
    send_type = forms.ChoiceField(
        label='Send Type', choices=(('smpp', 'SMPP'), ('http', 'HTTP')), initial='smpp',
        help_text='Choose the way to send SMS via gateway, smpp or http'
    )
    user_uid = forms.CharField(
        label='Gateway User', max_length=50, required=False,
        help_text='Select a user from gateway (optional, defaults to environment credentials)'
    )
    src_addr = forms.CharField(
        label='Header', max_length=20, initial="JasminSMS",
        help_text="Header (from) field, it's represent the source address")
    dst_addr = forms.CharField(
        label='MSISDN', max_length=20, initial='',
        help_text='MSISDN (to) field, it\'s represent the numbers, example: +1234567890'
    )
    text = forms.CharField(
        label='Message', max_length=500, widget=forms.Textarea(),
        help_text='Message (content) field, it\'s represent the message content'
    )


class CampaignForm(forms.ModelForm):
    class Meta:
        model = Campaign
        fields = ('name', 'uid', 'source_addr', 'message', 'recipients', 'scheduled_at')
        widgets = {
            'message': forms.Textarea(attrs={'rows': 4}),
            'recipients': forms.Textarea(attrs={'rows': 5}),
            'scheduled_at': forms.DateTimeInput(format='%Y-%m-%dT%H:%M:%S', attrs={'type': 'datetime-local', 'step': '1'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class ConfigSnapshotForm(forms.ModelForm):
    class Meta:
        model = ConfigSnapshot
        fields = ('note',)
        widgets = {'note': forms.TextInput(attrs={'class': 'form-control'})}
