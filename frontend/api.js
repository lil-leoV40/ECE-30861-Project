// Browser requests for the contract in project.yaml.
export function createApi(baseUrl) {
  const base = new URL(baseUrl);
  if (!['http:', 'https:'].includes(base.protocol)) {
    throw new Error('Backend URL must use HTTP or HTTPS.');
  }
  if (base.username || base.password || base.search || base.hash) {
    throw new Error('Backend URL must not contain credentials, a query, or a fragment.');
  }
  if (!base.pathname.endsWith('/')) base.pathname += '/';

  async function request(path, options = {}) {
    let response;
    try {
      response = await fetch(new URL(path, base), {
        ...options,
        redirect: 'error',
        signal: AbortSignal.timeout(120_000),
      });
    } catch (error) {
      if (error.name === 'TimeoutError') {
        throw new Error('The request timed out. Processing may still continue.');
      }
      throw new Error('Could not connect to the service. Please try again later.');
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(typeof body?.message === 'string'
        ? body.message : `Request failed (HTTP ${response.status}).`);
    }
    return response;
  }

  return {
    async embed(file, aiStatus, aiTools) {
      const body = new FormData();

      body.append('file', file);
      if (!/\.(wav|mp3)$/i.test(file.name)) {
        body.append('ai_status', aiStatus);
        aiTools.forEach(tool => body.append('ai_tools', tool));
      }

      return (
        await request('watermark-jobs', { method: 'POST', body })
      ).json();
    },
    async getJob(jobId) {
      return (await request(`watermark-jobs/${encodeURIComponent(jobId)}`)).json();
    },
    async download(jobId) {
      const response = await request(
        `watermark-jobs/${encodeURIComponent(jobId)}/result`
      );
      const file = await response.blob();

      if (file.size === 0) {
        throw new Error('The service returned an empty processed file. Please try again.');
      }

      return file;
    },
    async detect(file) {
      const body = new FormData();
      body.append('file', file);
      return (await request('detect', { method: 'POST', body })).json();
    },
  };
}
