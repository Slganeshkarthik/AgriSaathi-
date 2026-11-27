import React, { useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { Field, SelectField } from './DecisionFields';
import { ModelStatus, SourceLinks, providerName } from './DecisionResults';

const directory = 'https://www.myscheme.gov.in/';
const MAX_FILE = 2 * 1024 * 1024;
const fits = { 'worth-checking': 'Worth checking', 'needs-verification': 'Needs verification', 'may-not-fit': 'May not fit' };

export function SchemeForm({ options, busy, onSubmit }) {
  const input = useRef(null);
  const [files, setFiles] = useState([]);
  const maxDocuments = options.max_documents;
  const tooMany = files.length > maxDocuments;
  const tooLarge = files.some(file => file.size > MAX_FILE);
  const fileError = tooMany ? `Choose up to ${maxDocuments} files.` : tooLarge ? 'Choose files under 2 MB each.' : '';

  function clearFiles() {
    input.current.value = '';
    setFiles([]);
  }

  return (
    <form className="decision-card decision-form" onSubmit={onSubmit} encType="multipart/form-data">
      <h2>Find support for your farm</h2>
      <p>Choose your needs, add supporting documents, or use both.</p>
      <fieldset disabled={busy}>
        <SelectField label="What support do you need?" name="goal" options={options.goals} defaultValue="any" />
        <SelectField label="State or union territory" name="state" defaultValue="" options={[
          ['', 'Select if known'], ...options.states.map(state => [state, state]),
        ]} />
        <SelectField label="How do you farm?" name="role" options={options.roles} defaultValue="unknown" />
        <div className="decision-pair">
          <SelectField label="Landholding" name="land_band" options={options.land_bands} defaultValue="unknown" />
          <SelectField label="Age band" name="age_band" options={options.age_bands} defaultValue="unknown" />
        </div>
        <div className="scheme-upload">
          <Field label="Supporting documents" optional>
            <input
              ref={input} type="file" name="documents" accept=".pdf,.docx,.txt" multiple
              aria-describedby="scheme-upload-help" onChange={event => setFiles(Array.from(event.target.files))}
            />
          </Field>
          <p id="scheme-upload-help">Up to {maxDocuments} PDF, DOCX, or TXT files, 2 MB each. Use selectable text, redact ID and bank details, and keep PDFs within {options.max_pdf_pages} pages.</p>
          {files.length > 0 && <button type="button" className="scheme-clear" onClick={clearFiles}>Clear selected files</button>}
          {fileError && <p role="alert">{fileError}</p>}
        </div>
        <p className="scheme-privacy">AgriConnect processes uploads in memory. LM Studio reads selected passages locally. Gemini receives your form selections and public scheme references.</p>
        <button className="decision-submit" type="submit" disabled={Boolean(fileError)}>
          {busy ? 'Researching schemes…' : 'Research schemes'} <span aria-hidden="true">→</span>
        </button>
      </fieldset>
    </form>
  );
}

export function SchemeOverview() {
  return (
    <section className="decision-card decision-empty">
      <h2>Government schemes for farmers</h2>
      <p>Check relevant schemes, what each offers, and the requirements to confirm before you apply.</p>
      <div className="decision-empty-note">
        <strong>Documents you can use</strong>
        <p>Try a redacted land record, lease, soil report, or notes about your farm.</p>
      </div>
      <a className="scheme-link" href={directory} target="_blank" rel="noreferrer">Browse the official myScheme directory</a>
    </section>
  );
}

function SubmittedDocuments({ documents, names, models }) {
  if (!documents.length) return null;
  const localUsed = models.some(model => model.provider === 'local' && model.status === 'used');
  return (
    <details className="decision-details scheme-document-status" open>
      <summary>Document status</summary>
      <ul>
        {documents.map(document => (
          <li key={document.number}>
            <strong>Document {document.number}{names[document.number - 1] && ` · ${names[document.number - 1]}`}</strong>
            <p>{document.status === 'read' ? (localUsed ? 'Passages supplied to LM Studio.' : 'Text was extracted. LM Studio did not return a usable assessment.') : document.message}</p>
          </li>
        ))}
      </ul>
    </details>
  );
}

export function SchemeResults({ data }) {
  const hasAssessments = data.results.some(item => item.assessments.length > 0);
  const anyModel = data.models.some(model => model.status === 'used');
  const checked = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })
    .format(new Date(data.reviewed_on));

  return (
    <div className="decision-results">
      <section className="decision-card decision-report" aria-label="Government scheme report">
        <h2>Scheme research</h2>
        <p>Official references reviewed {checked}. Confirm current eligibility and application windows with the programme office.</p>
        <ModelStatus models={data.models} />
        <SubmittedDocuments documents={data.documents} models={data.models} names={data.documentNames} />
        {!hasAssessments && <p className="decision-notice">{anyModel
          ? 'The models did not identify a clear match. Review the references below or try a different support goal.'
          : 'AI research is unavailable. You can still review the official references below.'}</p>}
        <a className="scheme-link" href={data.directory_url} target="_blank" rel="noreferrer">Find more central and state schemes on myScheme</a>
      </section>
      {data.results.map(({ scheme, assessments }) => (
        <article className="decision-card decision-report" key={scheme.id}>
          <div className="decision-crop-title"><h2>{scheme.title}</h2><span>{scheme.state || 'Central programme'}</span></div>
          <p>{scheme.benefit}</p>
          <dl className="scheme-criteria">
            <div><dt>Who should check</dt><dd>{scheme.criteria}</dd></div>
            <div><dt>Where to start</dt><dd>{scheme.action}</dd></div>
          </dl>
          {assessments.map(assessment => (
            <section className="decision-review" key={assessment.provider}>
              <h3>{providerName[assessment.provider]} <span>{fits[assessment.fit]}</span></h3>
              <p>{assessment.reason}</p><p><strong>Verify</strong> {assessment.verify}</p>
              <SourceLinks ids={assessment.sources} sources={[scheme, ...data.document_sources]} />
            </section>
          ))}
          {assessments.length === 0 && <p className="scheme-reference-label">Official reference</p>}
          <div className="scheme-actions">
            <a href={scheme.url} target="_blank" rel="noreferrer">Official criteria</a>
            {scheme.action_url && <a href={scheme.action_url} target="_blank" rel="noreferrer">Programme portal</a>}
          </div>
        </article>
      ))}
    </div>
  );
}

const { arrayOf, bool, func, number, shape, string } = PropTypes;
const pairs = arrayOf(arrayOf(string));
const files = arrayOf(shape({ number, status: string, message: string }));
const models = arrayOf(shape({ provider: string, status: string, model: string }));

SchemeForm.propTypes = {
  options: shape({ states: arrayOf(string), goals: pairs, roles: pairs, land_bands: pairs, age_bands: pairs,
    max_documents: number, max_pdf_pages: number }).isRequired,
  busy: bool, onSubmit: func.isRequired,
};
SubmittedDocuments.propTypes = { documents: files.isRequired, names: arrayOf(string).isRequired, models: models.isRequired };
SchemeResults.propTypes = {
  data: shape({
    reviewed_on: string, directory_url: string, models, documents: files, documentNames: arrayOf(string),
    document_sources: arrayOf(shape({ id: string, title: string })),
    results: arrayOf(shape({
      scheme: shape({ id: string, title: string, state: string, benefit: string, criteria: string,
        action: string, url: string, action_url: string }),
      assessments: arrayOf(shape({ provider: string, fit: string, reason: string, verify: string, sources: arrayOf(string) })),
    })),
  }).isRequired,
};
