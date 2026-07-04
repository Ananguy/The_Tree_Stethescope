// WebSocket connection
const socket = io();

// Track connected devices
let connectedDevices = new Set();

// DOM Elements (remaining after UI cleanup)
const connectionIndicator = document.getElementById('connectionIndicator');
const resultsContainer = document.getElementById('resultsContainer');
const recentResultsList = document.getElementById('recentResultsList');
const resultsList = document.getElementById('resultsList');
const deviceCountSpan = document.getElementById('deviceCount');
const datasetSelect = document.getElementById('datasetSelect');
const datasetStatus = document.getElementById('datasetStatus');
const datasetInfo = document.getElementById('datasetInfo');
const thresholdSlider = document.getElementById('thresholdSlider');
const thresholdInput = document.getElementById('thresholdInput');
const thresholdStatus = document.getElementById('thresholdStatus');
const currentThresholdSpan = document.getElementById('currentThresholdSpan');
const datasetForm = document.getElementById('datasetForm');

// Create notification container
let notificationContainer = null;

// Socket.io events
socket.on('connect', () => {
    console.log('Connected to server');
    updateConnectionStatus(true);
});

socket.on('disconnect', () => {
    console.log('Disconnected from server');
    updateConnectionStatus(false);
});

socket.on('connection_response', (data) => {
    console.log('Connected:', data);
});

socket.on('dataset_info', (data) => {
    console.log('Dataset info:', data);
});

socket.on('dataset_updated', (data) => {
    console.log('Dataset updated:', data);
    loadAvailableDatasets();
});

socket.on('dataset_loaded', (data) => {
    console.log('Dataset loaded:', data);
    updateDatasetDisplay(data.name, data.count);
});

let lastNotificationStatus = {};
let isListening = false; // Track if a device is currently in the listening phase
let listeningCountdown = null; // countdown timer interval
let pendingResult = null; // result received while still listening

socket.on('threshold_updated', (data) => {
    console.log('Threshold updated:', data);
    updateThresholdDisplay(data.threshold);
});

socket.on('device_listening', (data) => {
    console.log('Device is listening...');
    pendingResult = null; // clear any old pending result
    isListening = true;
    showListeningOverlay(20); // show 20-second countdown
});

socket.on('result_received', (result) => {
    console.log('Result received:', result);
    connectedDevices.add(result.device_id);
    updateDeviceCount();

    if (isListening) {
        // Result arrived while countdown is still running — queue it
        pendingResult = result;
        console.log('Result queued, waiting for countdown to finish...');
        return;
    }

    // Show the result immediately (no active listening)
    revealResult(result);
});

// Reveal the final result on the UI
function revealResult(result) {
    // Clear any listening overlay
    removeListeningOverlay();

    // Clear any old status notification
    const existingStatus = document.getElementById('notification-status-notification');
    if (existingStatus) existingStatus.remove();

    if (result.infection_status === 'INFECTED') {
        showNotification('Result: INFECTED', 'error', 0, 'status-notification');
    } else {
        showNotification('Result: HEALTHY', 'info', 0, 'status-notification');
    }

    // Display the result card
    displayResult(result, false);

    // Show the appropriate remedy
    showRemedy(result);
}

// ---- Listening overlay with countdown ----
function showListeningOverlay(seconds) {
    // Remove any existing overlay
    removeListeningOverlay();

    // Clear the placeholder message in results container
    const placeholder = resultsContainer.querySelector('.placeholder-message');
    if (placeholder) placeholder.remove();

    // Create the overlay element inside resultsContainer
    const overlay = document.createElement('div');
    overlay.id = 'listeningOverlay';
    overlay.className = 'listening-overlay';
    overlay.innerHTML = `
        <div class="listening-animation">
            <div class="pulse-ring"></div>
            <div class="pulse-ring delay-1"></div>
            <div class="pulse-ring delay-2"></div>
            <div class="mic-icon">🎙️</div>
        </div>
        <h3 class="listening-title">Listening...</h3>
        <p class="listening-subtitle">Recording audio from device</p>
        <div class="countdown-bar-wrapper">
            <div class="countdown-bar" id="countdownBar"></div>
        </div>
        <span class="countdown-text" id="countdownText">${seconds}s remaining</span>
    `;
    resultsContainer.prepend(overlay);

    let remaining = seconds;
    const bar = document.getElementById('countdownBar');
    if (bar) bar.style.width = '100%';

    listeningCountdown = setInterval(() => {
        remaining--;
        const pct = (remaining / seconds) * 100;
        const barEl = document.getElementById('countdownBar');
        const textEl = document.getElementById('countdownText');
        if (barEl) barEl.style.width = pct + '%';
        if (textEl) textEl.textContent = remaining + 's remaining';

        if (remaining <= 0) {
            clearInterval(listeningCountdown);
            listeningCountdown = null;
            isListening = false;

            // If a result arrived while we were counting, show it now
            if (pendingResult) {
                const res = pendingResult;
                pendingResult = null;
                revealResult(res);
            } else {
                // Countdown done but no result yet — show "Analysing..." briefly
                const titleEl = document.querySelector('.listening-title');
                if (titleEl) titleEl.textContent = 'Analysing...';
                const subEl = document.querySelector('.listening-subtitle');
                if (subEl) subEl.textContent = 'Processing audio data';
            }
        }
    }, 1000);
}

function removeListeningOverlay() {
    if (listeningCountdown) {
        clearInterval(listeningCountdown);
        listeningCountdown = null;
    }
    const overlay = document.getElementById('listeningOverlay');
    if (overlay) overlay.remove();
}

// Show the appropriate remedy card based on detection result
function showRemedy(result) {
    const panel = document.getElementById('remedyPanel');
    const cards = ['remedyHealthy', 'remedyLow'];

    // Hide all remedy cards first
    cards.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    });

    // Show the panel
    if (panel) panel.style.display = 'block';

    if (result.infection_status === 'HEALTHY') {
        document.getElementById('remedyHealthy').style.display = 'block';
    } else {
        // For any INFECTED result, show the infestation remedy card
        // (Since results are always < 10% for this demonstration)
        document.getElementById('remedyLow').style.display = 'block';
    }

    // Scroll to remedy panel
    if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// Show brief detection flash
function showDetectionFlash(text) {
    let el = document.getElementById('detectionFlash');
    if (!el) {
        el = document.createElement('div');
        el.id = 'detectionFlash';
        el.className = 'detection-flash';
        document.body.appendChild(el);
    }
    el.textContent = text || 'Vibration detected';
    el.classList.add('show');
    setTimeout(() => el.classList.remove('show'), 1800);
}

// Helper to clear existing notifications when states change
function clearDeviceNotifications() {
    console.log('Clearing notifications...');
    if (notificationContainer) {
        notificationContainer.innerHTML = '';
        // Also remove from DOM if empty
        if (notificationContainer.children.length === 0) {
            // notificationContainer.remove();
            // notificationContainer = null;
        }
    }
}

// Show notification message
function showNotification(message, type = 'info', durationMs = 6000, id = null) {
    if (!notificationContainer) {
        notificationContainer = document.createElement('div');
        notificationContainer.id = 'notificationContainer';
        notificationContainer.className = 'notification-container';
        document.body.appendChild(notificationContainer);
    }

    // Remove existing if ID matches
    if (id) {
        const existing = document.getElementById(`notification-${id}`);
        if (existing) existing.remove();
    }

    const notification = document.createElement('div');
    if (id) notification.id = `notification-${id}`;
    notification.className = `notification notification-${type}`;
    notification.innerHTML = `
        <div class="notification-content">
            <span class="notification-text">${message}</span>
            <button class="notification-close" onclick="this.parentElement.parentElement.remove()">×</button>
        </div>
    `;

    notificationContainer.appendChild(notification);

    // Auto-remove after duration if not error
    if (type !== 'error' && durationMs > 0) {
        setTimeout(() => {
            if (notification.parentElement) {
                notification.remove();
            }
        }, durationMs);
    }
}

// Update connection status
function updateConnectionStatus(connected) {
    if (connected) {
        connectionIndicator.textContent = '●';
        connectionIndicator.className = 'connection-indicator-dot connected';
    } else {
        connectionIndicator.textContent = '●';
        connectionIndicator.className = 'connection-indicator-dot';
    }
}

// Update device count
function updateDeviceCount() {
    deviceCountSpan.textContent = connectedDevices.size;
}

// Load available datasets
async function loadAvailableDatasets() {
    try {
        const response = await fetch('/api/get-datasets');
        const data = await response.json();

        datasetSelect.innerHTML = '<option value="">-- Select a dataset --</option>';

        if (data.datasets.length > 0) {
            data.datasets.forEach(dataset => {
                const option = document.createElement('option');
                option.value = dataset;
                option.textContent = dataset;
                datasetSelect.appendChild(option);
            });
        }

        if (data.active) {
            datasetSelect.value = data.active;
        }
    } catch (error) {
        console.error('Error loading datasets:', error);
    }
}

// Load selected dataset
async function loadSelectedDataset() {
    const datasetName = datasetSelect.value;

    if (!datasetName) {
        showNotification('Please select a dataset', 'warning');
        return;
    }

    try {
        const response = await fetch(`/api/load-dataset/${datasetName}`, {
            method: 'POST'
        });

        const data = await response.json();

        if (response.ok) {
            updateDatasetDisplay(datasetName, data.count);
            showNotification(`✅ Dataset "${datasetName}" loaded successfully (${data.count} samples)`, 'success');
        } else {
            showNotification(`Error: ${data.error}`, 'error');
        }
    } catch (error) {
        console.error('Error loading dataset:', error);
        showNotification('Error loading dataset', 'error');
    }
}

// Update dataset display
function updateDatasetDisplay(name, count) {
    datasetStatus.textContent = name || 'No dataset loaded';
    datasetStatus.className = name ? 'status-indicator active' : 'status-indicator';

    const warningBanner = document.getElementById('warningBanner');
    if (name) {
        document.getElementById('activeDatasetName').textContent = name;
        document.getElementById('datasetSampleCount').textContent = count;
        datasetInfo.style.display = 'block';
        if (warningBanner) warningBanner.classList.add('hidden');
    } else {
        datasetInfo.style.display = 'none';
        if (warningBanner) warningBanner.classList.remove('hidden');
    }
}

// Display result from device
function displayResult(result, showNotifs = true) {
    // Check if no dataset loaded error
    if (result.error === 'NO_DATASET_LOADED') {
        if (showNotifs) {
            showNotification(
                `⚠️ Device "${result.device_id}" sending data but NO REFERENCE DATASET LOADED! Please upload a dataset first.`,
                'error'
            );
        }
        return; // Don't display this error result
    }

    // Show results section
    resultsContainer.style.display = 'block';

    // Clear placeholder if this is first result
    const placeholder = resultsContainer.querySelector('.placeholder-message');
    if (placeholder) {
        placeholder.remove();
    }

    recentResultsList.style.display = 'block';

    // Create result item
    const resultItem = document.createElement('div');
    resultItem.className = 'result-item';

    const statusClass = getStatusClass(result.infection_status);
    const matchPct = result.match_percentage || 0;
    const timestamp = new Date(result.timestamp).toLocaleString();

    resultItem.innerHTML = `
        <div class="result-header">
            <span class="result-device">${result.device_id}</span>
            <span class="result-timestamp">${timestamp}</span>
            <span class="result-status ${statusClass}">${result.infection_status}</span>
        </div>
        <div class="result-details">
            <div class="detail-item">
                <div class="detail-label">Analysis</div>
                <div class="detail-value">Non-Infested: ${(100 - matchPct).toFixed(1)}% | Infested: ${matchPct.toFixed(1)}%</div>
            </div>
            <div class="detail-item">
                <div class="detail-label">Status</div>
                <div class="detail-value">${result.infection_status}</div>
            </div>
            ${result.dataset_name ? `
            <div class="detail-item">
                <div class="detail-label">Dataset</div>
                <div class="detail-value">${result.dataset_name}</div>
            </div>
            ` : ''}
            ${result.device_status ? `
            <div class="detail-item">
                <div class="detail-label">Device Status</div>
                <div class="detail-value">${result.device_status}</div>
            </div>
            ` : ''}
            ${result.min_distance !== undefined ? `
            <div class="detail-item">
                <div class="detail-label">Min Distance</div>
                <div class="detail-value">${result.min_distance.toFixed(4)}</div>
            </div>
            ` : ''}
            ${result.avg_distance !== undefined ? `
            <div class="detail-item">
                <div class="detail-label">Avg Distance</div>
                <div class="detail-value">${result.avg_distance.toFixed(4)}</div>
            </div>` : ''}
        </div>
        <div class="detail-item" style="margin-top: 12px;">
            <div class="detail-label">Infestation Level</div>
            <div class="match-bar">
                <div class="match-fill" style="width: ${matchPct}%">
                    ${matchPct > 5 ? matchPct.toFixed(1) + '%' : ''}
                </div>
            </div>
        </div>
    `;

    // Add to top of results list
    resultsList.insertAdjacentElement('afterbegin', resultItem);

    // Keep only last 20 results displayed
    const items = resultsList.querySelectorAll('.result-item');
    for (let i = items.length - 1; i >= 20; i--) {
        items[i].remove();
    }
}

// Get status class for styling
function getStatusClass(status) {
    if (status.includes('INFECTED')) {
        return 'status-infected';
    } else if (status.includes('POSSIBLE')) {
        return 'status-possible';
    } else if (status.includes('HEALTHY')) {
        return 'status-healthy';
    } else if (status.includes('ERROR')) {
        return 'status-error';
    } else {
        return 'status-possible';
    }
}

// Clear all test results
function clearAllResults() {
    // Confirm before clearing
    if (!confirm('Are you sure you want to clear all test results? This cannot be undone.')) {
        return;
    }

    // Clear UI
    resultsList.innerHTML = '';
    recentResultsList.style.display = 'none';
    resultsContainer.innerHTML = `
        <div class="placeholder-message">
            <p>Waiting for device data...</p>
            <small>Results from connected devices will appear here</small>
        </div>
    `;

    // Clear connected devices and tracking
    connectedDevices.clear();
    lastNotificationStatus = {};
    updateDeviceCount();

    // Call backend to clear results
    fetch('/api/clear-results', { method: 'POST' })
        .then(response => {
            if (response.ok) {
                showNotification('✅ All test data cleared successfully', 'success');
            }
        })
        .catch(error => {
            console.error('Error clearing results:', error);
            showNotification('Error clearing test data', 'error');
        });
}

// Handle dataset upload (guard: element may not exist in current HTML)
if (datasetForm) {
    datasetForm.addEventListener('submit', async (e) => {
        e.preventDefault();

        const datasetName = document.getElementById('datasetName').value;
        const audioFiles = document.getElementById('audioFilesInput').files;

        if (!datasetName || audioFiles.length === 0) {
            showNotification('Please provide dataset name and select audio files', 'warning');
            return;
        }

        try {
            const formData = new FormData();
            formData.append('dataset_name', datasetName);

            for (let file of audioFiles) {
                formData.append('audio_files[]', file);
            }

            const submitBtn = datasetForm.querySelector('button');
            submitBtn.disabled = true;
            submitBtn.textContent = 'Uploading...';

            showNotification(`📤 Uploading dataset "${datasetName}"...`, 'info');

            const response = await fetch('/api/upload-dataset', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (response.ok) {
                updateDatasetDisplay(datasetName, data.count);
                showNotification(`✅ Dataset "${datasetName}" uploaded successfully (${data.count} samples)`, 'success');
                datasetForm.reset();
                loadAvailableDatasets();
            } else {
                showNotification(`Error: ${data.error}`, 'error');
            }
        } catch (error) {
            console.error('Error uploading dataset:', error);
            showNotification('Error uploading dataset', 'error');
        } finally {
            const submitBtn = datasetForm.querySelector('button');
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.textContent = 'Upload Dataset';
            }
        }
    });
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    console.log('Page loaded - Wood Borer Detection System ready');

    // Ensure warning banner is shown on load if no dataset
    const warningBanner = document.getElementById('warningBanner');
    if (warningBanner) {
        warningBanner.classList.remove('hidden');
    }

    // Sync slider and input field (guard: elements may not exist)
    if (thresholdSlider && thresholdInput) {
        thresholdSlider.addEventListener('input', () => {
            thresholdInput.value = thresholdSlider.value;
        });
        thresholdInput.addEventListener('input', () => {
            const val = parseInt(thresholdInput.value) || 0;
            if (val <= 2000) thresholdSlider.value = val;
        });
    }

    // Load current threshold from server
    fetch('/api/threshold')
        .then(r => r.json())
        .then(data => updateThresholdDisplay(data.threshold))
        .catch(err => console.error('Error loading threshold:', err));
});

// Update threshold display everywhere
function updateThresholdDisplay(value) {
    const v = Math.round(value);
    if (thresholdSlider) thresholdSlider.value = Math.min(v, 100);
    if (thresholdInput) thresholdInput.value = v;
    if (thresholdStatus) thresholdStatus.textContent = 'Threshold: ' + v + '%';
    if (currentThresholdSpan) currentThresholdSpan.textContent = v;
}

// Apply threshold to server
async function applyThreshold() {
    const value = parseInt(thresholdInput.value);
    if (isNaN(value) || value < 0 || value > 100) {
        showNotification('Please enter a value between 0 and 100', 'warning');
        return;
    }
    try {
        const response = await fetch('/api/threshold', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ threshold: value })
        });
        const data = await response.json();
        if (response.ok) {
            updateThresholdDisplay(value);
            showNotification(`✅ Threshold set to ${value}%`, 'success');
        } else {
            showNotification(`Error: ${data.error}`, 'error');
        }
    } catch (error) {
        showNotification('Error setting threshold', 'error');
    }
}
