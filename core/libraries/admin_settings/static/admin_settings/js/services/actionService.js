'use strict';

export class ActionService {
    static async execute(url, {actionKey, actionSubType, actionType, data, csrfToken, signal}) {
        const envelope = {
            action_key: actionKey,
            action_type: actionType,
            action_sub_type: actionSubType,
            data,
        };
        let response;
        if (actionType === 'GET') {
            const target = new URL(url, window.location.href);
            target.searchParams.set('action_key', envelope.action_key);
            target.searchParams.set('action_type', envelope.action_type);
            target.searchParams.set('action_sub_type', envelope.action_sub_type);
            target.searchParams.set('data', JSON.stringify(envelope.data));
            response = await fetch(target, {signal});
        } else {
            response = await fetch(url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
                body: JSON.stringify(envelope),
                signal,
            });
        }
        let payload;
        try {
            payload = await response.json();
        } catch {
            throw new Error();
        }
        if (!response.ok) throw new Error(payload.error || 'Action request failed.');
        return payload;
    }
}
