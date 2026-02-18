document.addEventListener('DOMContentLoaded', () => {
    const searchForm = document.getElementById('search-form');
    const limitInput = document.getElementById('limit');
    const limitVal = document.getElementById('limit-val');
    const loader = document.getElementById('loader');
    const loaderMsg = document.getElementById('loader-msg');
    const resultsCard = document.getElementById('results-card');
    const resultsTable = document.getElementById('results-body');
    const downloadBtn = document.getElementById('download-btn');
    const countrySelect = document.getElementById('country');
    const cityInput = document.getElementById('city');
    const citySuggestions = document.getElementById('city-suggestions');

    downloadBtn.style.display = 'none';

    const CITY_MAP = {
        USA: ['New York', 'Los Angeles', 'Chicago', 'Houston', 'Phoenix', 'San Francisco', 'Dallas', 'Seattle'],
        UK: ['London', 'Manchester', 'Birmingham', 'Leeds', 'Glasgow', 'Liverpool', 'Bristol', 'Edinburgh'],
        Pakistan: ['Karachi', 'Lahore', 'Islamabad', 'Faisalabad', 'Peshawar', 'Rawalpindi', 'Multan'],
        Canada: ['Toronto', 'Vancouver', 'Montreal', 'Calgary', 'Ottawa', 'Edmonton', 'Winnipeg'],
        Australia: ['Sydney', 'Melbourne', 'Brisbane', 'Perth', 'Adelaide', 'Gold Coast'],
        Germany: ['Berlin', 'Munich', 'Hamburg', 'Frankfurt', 'Cologne', 'Stuttgart', 'Dusseldorf'],
        France: ['Paris', 'Lyon', 'Marseille', 'Toulouse', 'Nice', 'Bordeaux', 'Strasbourg'],
        UAE: ['Dubai', 'Abu Dhabi', 'Sharjah', 'Ajman'],
        India: ['Mumbai', 'Delhi', 'Bangalore', 'Chennai', 'Hyderabad', 'Pune', 'Kolkata'],
        'Saudi Arabia': ['Riyadh', 'Jeddah', 'Mecca', 'Medina', 'Dammam', 'Khobar'],
    };

    countrySelect.addEventListener('change', () => {
        const cities = CITY_MAP[countrySelect.value] || [];
        citySuggestions.innerHTML = cities.map(c => `<option value="${c}">`).join('');
        cityInput.value = '';
        cityInput.placeholder = cities.length ? `e.g. ${cities[0]}` : 'Enter city name';
    });

    limitInput.addEventListener('input', (e) => {
        limitVal.textContent = e.target.value;
    });

    // Animated loader messages
    const loaderMessages = [
        "🔍 Searching businesses in the area...",
        "📡 Fetching data from OpenStreetMap...",
        "🌐 Visiting business websites for emails...",
        "✅ Verifying leads (Name, Address, Phone, Website, Email)...",
        "📊 Almost done, preparing results..."
    ];
    let msgIndex = 0;
    let msgInterval = null;

    function startLoaderMessages() {
        msgIndex = 0;
        if (loaderMsg) loaderMsg.textContent = loaderMessages[0];
        msgInterval = setInterval(() => {
            msgIndex = (msgIndex + 1) % loaderMessages.length;
            if (loaderMsg) loaderMsg.textContent = loaderMessages[msgIndex];
        }, 3000);
    }

    function stopLoaderMessages() {
        if (msgInterval) clearInterval(msgInterval);
    }

    searchForm.addEventListener('submit', async (e) => {
        e.preventDefault();

        const data = {
            category: document.getElementById('category').value.trim(),
            country: document.getElementById('country').value,
            city: document.getElementById('city').value.trim(),
            limit: parseInt(limitInput.value)
        };

        if (!data.country) {
            alert('Please select a country.');
            return;
        }

        loader.style.display = 'flex';
        resultsCard.style.display = 'none';
        downloadBtn.style.display = 'none';
        startLoaderMessages();

        try {
            const response = await fetch('/search-leads', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });

            stopLoaderMessages();

            if (!response.ok) {
                const err = await response.json().catch(() => ({}));
                throw new Error(err.detail || 'Failed to fetch leads');
            }

            const result = await response.json();
            displayResults(result.data, result.count, result.requested, result.coverage_percent);

            loader.style.display = 'none';
            resultsCard.style.display = 'block';
            if (result.count > 0) downloadBtn.style.display = 'inline-flex';
            resultsCard.scrollIntoView({ behavior: 'smooth' });

        } catch (error) {
            stopLoaderMessages();
            console.error('Error:', error);
            alert('❌ Error: ' + error.message);
            loader.style.display = 'none';
        }
    });

    function displayResults(leads, found, requested, coveragePct) {
        resultsTable.innerHTML = '';

        // Update header with coverage info
        const countInfo = document.querySelector('.results-header h2');
        if (countInfo) {
            if (found === 0) {
                countInfo.textContent = 'No verified leads found';
            } else {
                const pct = coveragePct !== undefined ? coveragePct : Math.round((found / requested) * 100);
                countInfo.innerHTML = `
                    <span style="color:#f8fafc">${found} verified leads</span>
                    <span style="font-size:0.85rem; color:#94a3b8; margin-left:12px;">
                        (${pct}% of ${requested} requested)
                    </span>
                `;
            }
        }

        if (!leads || leads.length === 0) {
            resultsTable.innerHTML = `
                <tr>
                    <td colspan="6" style="text-align:center; color:var(--text-muted); padding:30px;">
                        😔 No fully verified leads found.<br>
                        <small>Try a different city, increase the limit, or try a broader category.</small>
                    </td>
                </tr>`;
            return;
        }

        leads.forEach((lead, index) => {
            const tr = document.createElement('tr');

            const websiteCell = lead.website && lead.website !== 'N/A'
                ? `<a href="${lead.website}" target="_blank" rel="noopener" style="color:#60a5fa; text-decoration:none; word-break:break-all;">${lead.website}</a>`
                : '<span style="color:var(--text-muted)">N/A</span>';

            const emailCell = lead.email && lead.email !== 'N/A'
                ? `<a href="mailto:${lead.email}" style="color:#34d399; text-decoration:none;">${lead.email}</a>`
                : '<span style="color:var(--text-muted)">N/A</span>';

            const hoursCell = lead.opening_hours && lead.opening_hours !== 'N/A'
                ? `<span style="font-size:0.85rem">${lead.opening_hours}</span>`
                : '<span style="color:var(--text-muted); font-size:0.85rem">N/A</span>';

            tr.innerHTML = `
                <td><strong>${lead.name || 'N/A'}</strong></td>
                <td style="font-size:0.9rem">${lead.address || 'N/A'}</td>
                <td style="white-space:nowrap">${lead.phone || 'N/A'}</td>
                <td>${websiteCell}</td>
                <td>${emailCell}</td>
                <td>${hoursCell}</td>
            `;
            resultsTable.appendChild(tr);
        });
    }

    downloadBtn.addEventListener('click', async () => {
        const category = document.getElementById('category').value || 'leads';
        const country = document.getElementById('country').value || 'results';

        downloadBtn.disabled = true;
        downloadBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Preparing...';

        try {
            const response = await fetch(`/download-excel?category=${encodeURIComponent(category)}&country=${encodeURIComponent(country)}`);
            if (!response.ok) throw new Error('Download failed');

            const blob = await response.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `leads_${category.toLowerCase()}_${country.toLowerCase()}.xlsx`;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
        } catch (error) {
            console.error('Download Error:', error);
            alert('❌ Failed to download Excel file.');
        } finally {
            downloadBtn.disabled = false;
            downloadBtn.innerHTML = '<i class="fas fa-file-excel"></i> Download Excel';
        }
    });
});