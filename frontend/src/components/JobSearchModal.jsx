import { useState } from "react";
import { api } from "../api";
import { scoreClass } from "../utils";

// Keep in sync with MAX_RESULTS in backend/app/services/job_aggregator.py
const MAX_RESULTS = 100;

const EMPTY = { title: "", location: "", keywords: "", remote_only: false, score_results: true, min_score: 0 };

export default function JobSearchModal({ onClose, onImported, flash }) {
  const [form, setForm] = useState(EMPTY);
  const [results, setResults] = useState([]);
  const [selected, setSelected] = useState(new Set());
  const [searching, setSearching] = useState(false);
  const [importing, setImporting] = useState(false);
  const [errors, setErrors] = useState([]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));

  const setScoreResults = (e) => {
    const checked = e.target.checked;
    setForm((f) => ({ ...f, score_results: checked, min_score: checked ? f.min_score : 0 }));
  };

  const setMinScore = (e) => setForm((f) => ({ ...f, min_score: Number(e.target.value) }));

  const handleSearch = async (e) => {
    e.preventDefault();
    setSearching(true);
    setErrors([]);
    setResults([]);
    setSelected(new Set());
    try {
      const response = await api.searchJobs(form);
      setResults(response.results);
      setSelected(new Set(response.results.map((r) => r.link)));
      if (response.errors?.length) setErrors(response.errors);
      if (response.results.length === 0) flash("No jobs found. Try different search terms.");
    } catch (err) {
      flash(err.message || "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const toggleSelect = (link) => {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(link) ? next.delete(link) : next.add(link);
      return next;
    });
  };

  const toggleSelectAll = () => {
    setSelected((prev) => (prev.size === results.length ? new Set() : new Set(results.map((r) => r.link))));
  };

  const handleImport = async () => {
    setImporting(true);
    try {
      const selectedJobs = results.filter((r) => selected.has(r.link));
      const response = await api.importJobs(selectedJobs);
      flash(
        `Imported ${response.imported} job${response.imported === 1 ? "" : "s"}` +
        (response.skipped > 0 ? `, skipped ${response.skipped} duplicate${response.skipped === 1 ? "" : "s"}` : "")
      );
      onImported();
      onClose();
    } catch (err) {
      flash(err.message || "Import failed");
      setImporting(false);
    }
  };

  return (
    <div className="modal" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="sheet search-sheet">
        <h2>Search jobs</h2>
        <form onSubmit={handleSearch}>
          <label>Job title *</label>
          <input value={form.title} onChange={set("title")} required autoFocus placeholder="software engineer" />

          <div className="field-row">
            <div>
              <label>Location</label>
              <input value={form.location} onChange={set("location")} placeholder="remote, San Francisco…" />
            </div>
            <div>
              <label>Keywords</label>
              <input value={form.keywords} onChange={set("keywords")} placeholder="python, react" />
            </div>
          </div>

          <div className="checkbox-group">
            <label className="checkbox-row">
              <input type="checkbox" checked={form.remote_only} onChange={set("remote_only")} />
              Remote only
            </label>
            <label className="checkbox-row">
              <input type="checkbox" checked={form.score_results} onChange={setScoreResults} />
              Score results with AI
            </label>
          </div>

          <label className="slider-row">
            Min fit score: {form.min_score > 0 ? form.min_score : "0 (no minimum)"}
            <input
              type="range"
              min="0"
              max="100"
              step="5"
              value={form.min_score}
              onChange={setMinScore}
              disabled={!form.score_results}
            />
          </label>

          <p className="search-hint">
            Returns up to {MAX_RESULTS} jobs via Adzuna.
            {form.score_results
              ? " Ranked by fit to your profile."
              : " Unranked — fastest and free."}
          </p>

          <div className="foot">
            <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn primary" disabled={searching}>
              {searching ? "Searching…" : "Search jobs"}
            </button>
          </div>
        </form>

        {errors.length > 0 && (
          <div className="search-errors">
            {errors.map((err, i) => <div key={i}>{err}</div>)}
          </div>
        )}

        {results.length > 0 && (
          <>
            <div className="search-results-head">
              <span>{results.length} results</span>
              <button type="button" className="btn ghost small" onClick={toggleSelectAll}>
                {selected.size === results.length ? "Deselect all" : "Select all"}
              </button>
            </div>

            <div className="search-results">
              {results.map((job) => (
                <label key={job.link} className={`search-result ${selected.has(job.link) ? "selected" : ""}`}>
                  <input
                    type="checkbox"
                    checked={selected.has(job.link)}
                    onChange={() => toggleSelect(job.link)}
                  />
                  <div className="search-result-body">
                    <div className="search-result-top">
                      <span className="company">{job.company}</span>
                      {job.fit_score != null && (
                        <span className={`score ${scoreClass(job.fit_score)}`}>{job.fit_score}</span>
                      )}
                    </div>
                    <div className="role">{job.title}</div>
                    <div className="meta">
                      {job.location && <span className="tag">{job.location}</span>}
                      {job.salary && <span className="tag">{job.salary}</span>}
                      <span className={`tag source-tag source-${job.source}`}>{job.source}</span>
                    </div>
                  </div>
                </label>
              ))}
            </div>

            <div className="foot search-import-foot">
              <span className="selected-count">{selected.size} selected</span>
              <button
                type="button"
                className="btn primary"
                onClick={handleImport}
                disabled={selected.size === 0 || importing}
              >
                {importing ? "Importing…" : "Import selected"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
