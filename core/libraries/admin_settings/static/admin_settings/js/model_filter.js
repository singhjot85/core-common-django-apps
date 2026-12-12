'use strict';

document.addEventListener('DOMContentLoaded', () => {
    const filter = document.getElementById('model-filter-input');
    const groups = document.getElementById('model-groups-container');
    if (!filter || !groups) return;

    filter.addEventListener('input', () => {
        const query = filter.value.trim().toLowerCase();
        groups.querySelectorAll('.core-dashboard-app').forEach((group) => {
            const appMatches = group.dataset.appName.includes(query);
            let visible = appMatches;
            group.querySelectorAll('[data-model-name]').forEach((model) => {
                const matches = appMatches || model.dataset.modelName.includes(query);
                model.hidden = !matches;
                visible = visible || matches;
            });
            group.hidden = !visible;
        });
    });
});
