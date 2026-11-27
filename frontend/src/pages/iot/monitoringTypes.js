import PropTypes from 'prop-types';

export const deviceList = PropTypes.arrayOf(PropTypes.shape({
  id: PropTypes.string.isRequired,
  name: PropTypes.string.isRequired,
  zone: PropTypes.string.isRequired,
  active: PropTypes.number.isRequired,
  interval_seconds: PropTypes.number.isRequired,
  connectivity: PropTypes.string.isRequired,
  last_seen: PropTypes.number,
})).isRequired;

export const sensorChannel = PropTypes.shape({
  id: PropTypes.number.isRequired,
  name: PropTypes.string.isRequired,
  device_id: PropTypes.string.isRequired,
  hardware: PropTypes.string.isRequired,
  kind: PropTypes.string.isRequired,
  unit: PropTypes.string.isRequired,
  gpio: PropTypes.number.isRequired,
  active: PropTypes.number.isRequired,
  status: PropTypes.string,
  detail: PropTypes.string,
  observed_at: PropTypes.number,
  value: PropTypes.number,
});
export const sensorList = PropTypes.arrayOf(sensorChannel).isRequired;
