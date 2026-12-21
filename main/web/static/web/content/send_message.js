(function ($) {
    'use strict';

    const form = document.getElementById('sms-form');
    const composerText = form.dataset;
    const userSelect = form.elements.user_uid;
    const userStatus = document.getElementById('user-options-status');
    const message = form.elements.text;
    const maxLength = Number(message.dataset.maxLength);
    const count = document.getElementById('character-count');

    function updatePreview() {
        document.getElementById('preview-recipient').textContent = form.elements.dst_addr.value || composerText.recipient;
        document.getElementById('preview-sender').textContent = form.elements.src_addr.value || composerText.sender;
        document.getElementById('preview-message').textContent = message.value || composerText.message;

        const length = Array.from(message.value).length;
        count.textContent = length;
        count.classList.toggle('text-danger', length > maxLength);
        message.setCustomValidity(length > maxLength ? composerText.invalidCount : '');
    }

    form.addEventListener('input', updatePreview);
    updatePreview();

    if (form.querySelector('fieldset').disabled) return;

    function verifyUserSelection() {
        const option = userSelect.selectedOptions[0];
        userSelect.setCustomValidity(option?.hasAttribute('data-unverified') ? composerText.usersUnavailable : '');
    }

    userSelect.addEventListener('change', verifyUserSelection);
    verifyUserSelection();
    userStatus.textContent = composerText.loadingUsers;
    $.ajax({
        url: form.action + 'manage/',
        type: 'POST',
        data: {csrfmiddlewaretoken: form.elements.csrfmiddlewaretoken.value, s: 'list_users'},
        dataType: 'json'
    }).done(data => {
        const selected = userSelect.selectedOptions[0];
        userSelect.replaceChildren(userSelect.options[0]);
        (data.users || []).filter(user => user.status === 'enabled').forEach(user => {
            const label = `${user.uid} (${user.username})`;
            const option = new Option(user.has_password ? label : `${label} · ${composerText.noPassword}`, user.uid);
            option.disabled = !user.has_password;
            userSelect.add(option);
        });
        if (selected?.value) {
            const current = Array.from(userSelect.options).find(option => option.value === selected.value);
            if (!current || current.disabled) {
                if (current) current.remove();
                userSelect.add(selected);
            }
            userSelect.value = selected.value;
        }
        verifyUserSelection();
        userStatus.textContent = '';
    }).fail(xhr => {
        userStatus.textContent = composerText.usersUnavailable;
        if (xhr.status === 401) showAjaxError(xhr);
    });
})(jQuery);
