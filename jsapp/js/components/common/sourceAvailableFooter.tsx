import React from 'react'

const SOURCE_URL = 'https://github.com/tanuithecreator/kpi'

const styles: Record<string, React.CSSProperties> = {
  footer: {
    padding: '8px 16px',
    fontSize: '11px',
    color: 'var(--mantine-color-gray-6, #828ba5)',
    textAlign: 'center',
    borderTop: '1px solid var(--mantine-color-gray-3, #e1e3ea)',
  },
  link: {
    color: 'inherit',
    textDecoration: 'underline',
  },
}

// AGPL-3.0 §13 obliges a service operator to offer source to its users when
// the service is modified and network-accessible. This footer surfaces the
// link to our fork; do not remove without Legal review.
export default function SourceAvailableFooter() {
  return (
    <footer style={styles.footer}>
      Verst Forms is built on{' '}
      <a href='https://github.com/kobotoolbox/kpi' style={styles.link} target='_blank' rel='noopener noreferrer'>
        KoboToolbox
      </a>{' '}
      (AGPL-3.0). Modified source available at{' '}
      <a href={SOURCE_URL} style={styles.link} target='_blank' rel='noopener noreferrer'>
        {SOURCE_URL.replace('https://', '')}
      </a>
      .
    </footer>
  )
}
