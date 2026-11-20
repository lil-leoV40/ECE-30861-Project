import { createApi } from './api.js';
import { API_BASE_URL } from './config.js';

const $ = selector => document.querySelector(selector);
const form = $('#watermark-form');
const fileInput = $('#media-file');
const operation = $('#operation');
const submitButton = $('#submit-button');
const status = $('#status');
const errorBox = $('#error');
const results = $('#results');
const download = $('#download-link');
const detection = $('#detection-results');
const extensions = new Set(['png', 'jpg', 'jpeg', 'wav', 'mp3', 'mp4']);
let downloadUrl = null;

function clearResults() {
  status.textContent = '';
  status.hidden = true;
  errorBox.hidden = true;
  errorBox.textContent = '';
  results.hidden = true;
  $('#result-preview').hidden = true;
  $('#video-preview').hidden = true;
  $('#video-preview').pause();
  $('#video-preview').removeAttribute('src');
  $('#video-preview').load();
  detection.replaceChildren();
  $('#detection-note').hidden = true;
  download.hidden = true;
  download.removeAttribute('href');
  if (downloadUrl) URL.revokeObjectURL(downloadUrl);
  downloadUrl = null;
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

function validateFile(file) {
  if (!file) throw new Error('Select a file first.');
  if (!extensions.has(file.name.split('.').pop().toLowerCase())) {
    throw new Error('Unsupported file type. Choose PNG, JPEG, WAV, MP3, or MP4.');
  }
  if (!file.size) throw new Error('The selected file is empty.');
  if (file.size > 100_000_000) throw new Error('The selected file exceeds the 100 MB upload limit.');
}

function updateSubmit() {
  submitButton.disabled = true;
  fileInput.removeAttribute('aria-invalid');
  const file = fileInput.files[0];
  if (!file) return;
  try {
    validateFile(file);
    submitButton.disabled = false;
  } catch (error) {
    fileInput.setAttribute('aria-invalid', 'true');
    showError(error.message);
  }
}

function addResult(label, value) {
  const term = document.createElement('dt');
  const description = document.createElement('dd');
  term.textContent = label;
  description.textContent = String(value);
  detection.append(term, description);
}

function showDetection(result) {
  if (!result || typeof result.detected !== 'boolean' ||
      !Number.isFinite(result.confidence) || result.confidence < 0 ||
      result.confidence > 1 || !['image', 'audio', 'video'].includes(result.mediaKind)) {
    throw new Error('Could not read the detection results.');
  }
  addResult('Watermark detected', result.detected ? 'Yes' : 'No');
  if (result.mediaKind === 'image') {
    addResult('Watermark signal consistency', `${(result.confidence * 100).toFixed(1)}%`);
  }
  addResult('Media type', result.mediaKind);
  if (result.mediaKind === 'video') {
    addResult('Picture watermark', result.visualDetected ? 'Detected in sampled frames' : 'Not detected consistently');
    addResult('Audio watermark', result.audioPresent ? (result.audioDetected ? 'Detected' : 'Not detected') : 'Not applicable: no audio track');
    addResult('Audio watermark required', result.audioRequired ? 'Yes' : 'No: absent, silent, or shorter than 5 seconds');
    addResult('Frames sampled', result.sampledFrames);
  }
  if (typeof result.message === 'string') addResult('Details', result.message);
  if (result.detected) {
    const statuses = { generated: 'Generated using AI', edited: 'Edited using AI', both: 'Generated and edited using AI' };
    const tools = { unknown: 'Unknown', openai: 'OpenAI', midjourney: 'Midjourney', stable_diffusion: 'Stable Diffusion', flux: 'FLUX', firefly: 'Adobe Firefly', google: 'Google', other: 'Other' };
    if (typeof result.ai_status === 'string') addResult('Recorded AI usage', statuses[result.ai_status] || result.ai_status);
    if (Array.isArray(result.ai_tools)) addResult('Recorded AI tools', result.ai_tools.map(tool => tools[tool] || tool).join(', '));
    if (typeof result.payload === 'string') addResult('Encoded watermark (hex)', result.payload);
  }
  $('#detection-note').hidden = result.mediaKind !== 'image';
  results.hidden = false;
}

async function waitForJob(api, initialJob) {
  const started = Date.now();
  let job = initialJob;
  const jobId = job?.id;
  while (true) {
    if (!job || typeof job.id !== 'string' || !job.id || job.id !== jobId) {
      throw new Error('Could not read the processing status.');
    }
    if (job.status === 'completed') return job;
    if (job.status === 'failed') throw new Error(job.error || 'Watermark processing failed.');
    if (!['queued', 'processing'].includes(job.status)) {
      throw new Error('Could not read the processing status.');
    }
    status.textContent = job.status === 'queued'
      ? 'Queued. Waiting for processing...'
      : 'Processing media...';
    if (Date.now() - started >= 600_000) {
      throw new Error('Processing is taking longer than expected. It may still be running.');
    }
    await new Promise(resolve => setTimeout(resolve, 2000));
    job = await api.getJob(jobId);
  }
}

fileInput.addEventListener('change', () => {
  clearResults();
  const file = fileInput.files[0];

  $('#file-details').textContent = file
    ? `${file.name} (${(file.size / 1_000_000).toFixed(2)} MB)`
    : 'No file selected.';

  updateSurvey();
  updateSubmit();
});

function isAudioFile(file) {
  return /\.(wav|mp3)$/i.test(file?.name ?? '');
}

function updateSurvey() {
  const embedding = operation.value === 'embed';
  const survey = $('#ai-survey');
  submitButton.textContent = embedding ? 'Embed watermark' : 'Detect watermark';

  const needsSurvey = embedding && !isAudioFile(fileInput.files[0]);
  survey.hidden = !needsSurvey;

  survey.querySelectorAll('input, select').forEach(control => {
    control.disabled = !needsSurvey;
  });
}

operation.addEventListener('change', () => {
  clearResults();
  updateSurvey();
  updateSubmit();
});


updateSurvey();
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (submitButton.disabled) return;
  clearResults();
  const controls = [...form.elements];
  const disabledStates = controls.map(control => control.disabled);
  try {
    const file = fileInput.files[0];
    validateFile(file);
    const embedding = operation.value === 'embed';
    const aiStatus = $('#ai-status').value;

    const aiTools = [
      ...document.querySelectorAll('input[name="ai_tools"]:checked')
    ].map(input => input.value);

    if (embedding && !isAudioFile(file)) {
      if (!['generated', 'edited', 'both'].includes(aiStatus)) {
        throw new Error('Select how AI was used.');
      }

      if (aiTools.length < 1 || aiTools.length > 4) {
        throw new Error('Select 1 to 4 AI tools.');
      }
    }

    const api = createApi(API_BASE_URL);
    controls.forEach(control => { control.disabled = true; });
    form.setAttribute('aria-busy', 'true');
    status.textContent = 'Submitting...';
    status.hidden = false;
    if (embedding) {
      const job = await waitForJob(api, await api.embed(file, aiStatus, aiTools));
      status.textContent = 'Processing completed. Retrieving output...';
      downloadUrl = URL.createObjectURL(await api.download(job.id));
      download.href = downloadUrl;
      download.download = `watermarked-${file.name}`;
      if (/\.mp4$/i.test(file.name)) {
        $('#video-preview').src = downloadUrl;
        $('#video-preview').hidden = false;
      } else if (!isAudioFile(file)) {
        $('#result-preview').src = downloadUrl;
        $('#result-preview').hidden = false;
      }
      download.hidden = false;
      results.hidden = false;
      status.textContent = 'Your processed file is ready to download.';
    } else {
      showDetection(await api.detect(file));
      status.textContent = 'Detection completed.';
    }
  } catch (error) {
    status.textContent = 'Request could not be completed.';
    status.hidden = false;
    showError(error.message);
  } finally {
    controls.forEach((control, index) => { control.disabled = disabledStates[index]; });
    form.removeAttribute('aria-busy');
    updateSurvey();
    updateSubmit();
  }
});

window.addEventListener('pagehide', () => {
  if (downloadUrl) URL.revokeObjectURL(downloadUrl);
});
