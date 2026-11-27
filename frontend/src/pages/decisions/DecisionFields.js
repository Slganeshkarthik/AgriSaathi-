import React from 'react';
import PropTypes from 'prop-types';

export function Field({ label, optional, children }) {
  return <label className="decision-field"><span>{label}{optional && <small>Optional</small>}</span>{children}</label>;
}

export function SelectField({ label, name, options, defaultValue }) {
  return (
    <Field label={label}>
      <select name={name} defaultValue={defaultValue}>
        {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </Field>
  );
}

Field.propTypes = { label: PropTypes.string.isRequired, optional: PropTypes.bool, children: PropTypes.node.isRequired };
SelectField.propTypes = {
  label: PropTypes.string.isRequired, name: PropTypes.string.isRequired,
  options: PropTypes.arrayOf(PropTypes.arrayOf(PropTypes.string)).isRequired, defaultValue: PropTypes.string.isRequired,
};
