'use strict';

import {ActionService} from './services/actionService.js';

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-quick-action-form]').forEach((form) => {
        const status = form.querySelector('[role="status"]');
        const submit = form.querySelector('button[type="submit"]');
        const search = form.querySelector('input[type="search"]');
        const selection = form.querySelector('input[name="selection_id"]');
        const confirmation = form.querySelector('[data-confirmation]');
        const csrfToken = form.querySelector('[name="csrfmiddlewaretoken"]').value;
        const actionKey = form.dataset.actionKey;
        const actionSubType = form.dataset.actionSubType;
        const url = form.dataset.executeUrl;
        let controller;
        let timer;

        if (!search) submit.disabled = false;

        if (search) search.addEventListener('input', () => {
            selection.value = '';
            submit.disabled = true;
            const results = form.querySelector('.core-quick-action-results');
            results.replaceChildren();
            status.textContent = '';
            clearTimeout(timer);
            controller?.abort();

            const query = search.value.trim();
            if (query.length < Number(search.minLength)) return;
            timer = setTimeout(async () => {
                controller = new AbortController();
                try {
                    const payload = await ActionService.execute(url, {
                        actionKey, actionSubType, actionType: 'GET', data: {query},
                        signal: controller.signal,
                    });
                    if (!payload.data.results.length) status.textContent = form.dataset.emptyMessage;
                    payload.data.results.forEach((choice) => {
                        const item = document.createElement('li');
                        const button = document.createElement('button');
                        button.type = 'button';
                        button.textContent = choice.label;
                        button.addEventListener('click', () => {
                            selection.value = choice.id;
                            search.value = choice.label;
                            results.replaceChildren();
                            status.textContent = '';
                            submit.disabled = false;
                        });
                        item.append(button);
                        results.append(item);
                    });
                } catch (error) {
                    if (error.name !== 'AbortError') status.textContent = error.message || form.dataset.errorMessage;
                }
            }, 200);
        });

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const data = search ? {selection_id: selection.value} : {};
            if (confirmation) data.confirmed = confirmation.checked;
            submit.disabled = true;
            status.textContent = '';
            try {
                const payload = await ActionService.execute(url, {
                    actionKey, actionSubType, actionType: 'POST', data, csrfToken,
                });
                window.location.assign(payload.redirect_url || window.location.href);
            } catch (error) {
                status.textContent = error.message || form.dataset.errorMessage;
                submit.disabled = Boolean(search && !selection.value);
            }
        });
    });
});
