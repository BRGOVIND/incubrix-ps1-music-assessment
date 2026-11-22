const musicForm = document.getElementById("music-run-form");
const musicButton = document.getElementById("music-run-button");
const musicStatus = document.getElementById("music-run-status");
const musicResult = document.getElementById("music-run-result");

async function readMusicResponse(response) {
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); }
  catch {
    const reference = response.headers.get("x-vercel-id");
    throw new Error(`Music server returned HTTP ${response.status} instead of a result. ${response.status >= 500 ? "The deployment failed while processing this request." : "Check that the music API is available on this address."}${reference ? " Reference: " + reference : ""}`);
  }
  if (!response.ok) throw new Error(data.error?.message || `Music server returned HTTP ${response.status}.`);
  return data;
}

async function readJob(jobId) {
  const response = await fetch(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
  const data = await readMusicResponse(response);
  if (!response.ok) throw new Error(data.error?.message || "Could not read job status.");
  return data;
}

musicForm.addEventListener("submit", async event => {
  event.preventDefault();
  const prompt = document.getElementById("music-prompt").value.trim();
  const duration_s = Number(document.getElementById("music-duration").value);
  if (!prompt || !Number.isFinite(duration_s) || duration_s < 5 || duration_s > 300) {
    musicStatus.textContent = "Enter a mood and duration from 5 to 300 seconds.";
    return;
  }
  const payload = {prompt, duration_s, loopable: document.getElementById("music-loop").checked};
  const sectionText = document.getElementById("music-sections").value.trim();
  if (sectionText) {
    try {
      payload.sections = JSON.parse(sectionText);
      if (!Array.isArray(payload.sections)) throw new Error("Expected a list.");
    } catch (error) {
      musicStatus.textContent = `Sections must be a JSON list: ${error.message}`;
      return;
    }
  }
  musicButton.disabled = true;
  musicResult.hidden = true;
  musicStatus.textContent = "Composing four independent parts…";
  try {
    const response = await fetch("/api/v1/music/jobs", {
      method: "POST",
      headers: {"Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID()},
      body: JSON.stringify(payload)
    });
    let job = await readMusicResponse(response);
    if (!response.ok) throw new Error(job.error?.message || "Music request failed.");
    for (let attempt = 0; job.status === "queued" || job.status === "running"; attempt++) {
      if (attempt >= 90) throw new Error("Job still running. Use its job ID to check status later: " + job.job_id);
      musicStatus.textContent = `Composing… ${job.progress}%`;
      await new Promise(resolve => setTimeout(resolve, 2000));
      job = await readJob(job.job_id);
    }
    if (job.status !== "succeeded") throw new Error(job.error?.message || "Music generation failed.");
    musicResult.replaceChildren();
    const heading = document.createElement("h3");
    heading.textContent = "New score ready";
    const detail = document.createElement("p");
    detail.textContent = `Job ${job.job_id} · ${duration_s} seconds · four independent stems`;
    musicResult.append(heading, detail);
    const mix = job.result_links["mix.mp3"] || job.result_links["mix.wav"];
    if (mix) {
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.preload = "metadata";
      audio.src = mix;
      audio.className = "run-preview";
      musicResult.append(audio);
    }
    const links = document.createElement("div");
    links.className = "result-links";
    for (const [name, href] of Object.entries(job.result_links)) {
      const link = document.createElement("a");
      link.href = href;
      link.textContent = name;
      link.target = "_blank";
      link.rel = "noopener";
      links.append(link);
    }
    musicResult.append(links);
    musicResult.hidden = false;
    musicStatus.textContent = "Composition complete. Download outputs now; live-demo storage is temporary.";
  } catch (error) {
    musicStatus.textContent = `Run failed: ${error.message}`;
  } finally {
    musicButton.disabled = false;
  }
});
