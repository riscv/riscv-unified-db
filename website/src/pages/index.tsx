// Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
// SPDX-License-Identifier: BSD-3-Clause-Clear

import type {ReactNode} from 'react';
import Link from '@docusaurus/Link';
import useDocusaurusContext from '@docusaurus/useDocusaurusContext';
import Layout from '@theme/Layout';
import Heading from '@theme/Heading';
import CodeBlock from '@theme/CodeBlock';
import styles from './index.module.css';

// Import UDB logo as React component for CSS variable support
import UdbLogo from '@site/static/img/udb-navbar.svg';

function Hero(): ReactNode {
  const {siteConfig} = useDocusaurusContext();
  return (
    <header className={styles.hero}>
      <div className="container">
        <UdbLogo className={styles.heroLogo} />
        <Heading as="h1" className={styles.heroTitle}>
          RISC-V Unified Database
        </Heading>
        <p className={styles.heroTagline}>{siteConfig.tagline}</p>
        <p className={styles.heroSummary}>
          Extensions, instructions, CSRs, parameters, and profiles as validated YAML. Use the{' '}
          <code>riscv-udb</code> command or the Python API to query the data and generate headers,
          encodings, documents, and a C++ ISS.
        </p>
        <p className={styles.notice}>
          The UDB tools are now in Python.{' '}
          <Link to="/docs/getting-started/migrating-from-ruby">Migrating from Ruby →</Link>
        </p>
      </div>
    </header>
  );
}

const install = `uv tool install riscv-udb
riscv-udb --help`;

const tryIt = `riscv-udb list extension                    # all extensions
riscv-udb show instruction add              # one record as YAML
riscv-udb inspect extensions -c rv64        # extensions in a configuration
riscv-udb generate encoding --format c      # a C encoding header`;

function QuickStart(): ReactNode {
  return (
    <section className={styles.section}>
      <div className="container">
        <div className={styles.quickStart}>
          <div>
            <Heading as="h2" className={styles.sectionTitle}>
              Install
            </Heading>
            <p>
              You need only <a href="https://docs.astral.sh/uv/">uv</a>. The "riscv-udb" package includes the
              database.
            </p>
            <CodeBlock language="bash">{install}</CodeBlock>
          </div>
          <div>
            <Heading as="h2" className={styles.sectionTitle}>
              Try it
            </Heading>
            <p>
              Run <code>riscv-udb --help</code> at any command level to see the options.
            </p>
            <CodeBlock language="bash">{tryIt}</CodeBlock>
          </div>
        </div>
      </div>
    </section>
  );
}

interface Item {
  title: string;
  description: string;
  to: string;
  command?: string;
}

const audiences: Item[] = [
  {
    title: 'What is UDB?',
    description: 'The database, configurations, and overlays in more detail.',
    to: '/docs/what-is-udb',
  },
  {
    title: 'Get started',
    description: 'Install riscv-udb and run your first queries.',
    to: '/docs/getting-started/users',
  },
  {
    title: 'Use UDB',
    description: 'Query the data, check configurations, and generate artifacts.',
    to: '/docs/use',
  },
  {
    title: 'Get the data',
    description: 'Browse or download the resolved YAML and the JSON schemas.',
    to: '/docs/getting-started/data',
  },
  {
    title: 'Write data',
    description: 'Add or change extensions, instructions, CSRs, and IDL.',
    to: '/docs/data/spec-writers',
  },
  {
    title: 'Develop UDB',
    description: 'Work on the Python package, the generators, and the tools.',
    to: '/docs/develop/setup',
  },
];

function Audiences(): ReactNode {
  return (
    <section className={styles.section}>
      <div className="container">
        <Heading as="h2" className={styles.sectionTitle}>
          Start here
        </Heading>
        <div className={styles.audienceGrid}>
          {audiences.map((item) => (
            <Link key={item.title} to={item.to} className={styles.card}>
              <strong>{item.title} →</strong>
              <span>{item.description}</span>
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}

interface Group {
  title: string;
  items: Item[];
}

const capabilities: Group[] = [
  {
    title: 'Query and check',
    items: [
      {
        title: 'Read records',
        command: 'riscv-udb list · riscv-udb show',
        description: 'Any record as YAML or JSON',
        to: '/docs/getting-started/users#query-the-database',
      },
      {
        title: 'Ask about a configuration',
        command: 'riscv-udb inspect',
        description: 'Extensions, CSRs, and parameters of rv64, a profile, or your own design',
        to: '/docs/use/configurations',
      },
      {
        title: 'Check a configuration',
        command: 'riscv-udb validate cfg',
        description: 'Consistency and completeness, with clear errors',
        to: '/docs/use/configurations#validate-a-configuration',
      },
      {
        title: 'Customize the data',
        command: 'riscv-udb --overlay',
        description: 'Add custom extensions or change standard records',
        to: '/docs/use/overlays',
      },
    ],
  },
  {
    title: 'Generate',
    items: [
      {
        title: 'Configuration header',
        command: 'config-header',
        description: 'Parameter values as C or SystemVerilog',
        to: '/docs/use/generators#configuration-header',
      },
      {
        title: 'Encodings',
        command: 'encoding',
        description: 'Instruction encodings, CSR addresses, and exception codes as C, SystemVerilog, or Go',
        to: '/docs/use/generators#encodings',
      },
      {
        title: 'Instruction table',
        command: 'instruction-table',
        description: 'All instructions in one table',
        to: '/docs/use/generators',
      },
      {
        title: 'Extension documents',
        command: 'extension-document',
        description: 'AsciiDoc for extensions, with optional PDF',
        to: '/docs/use/generators#extension-pdfs',
      },
      {
        title: 'C++ ISS',
        command: 'cpp-hart',
        description: 'Trusim, a configured instruction-set simulator',
        to: '/docs/use/cpp-iss',
      },
      {
        title: 'Resolved database',
        command: 'resolved-database',
        description: 'One complete YAML file for each record',
        to: '/docs/getting-started/data',
      },
    ],
  },
  {
    title: 'Program and write data',
    items: [
      {
        title: 'Python API',
        command: 'import riscv_udb',
        description: 'Everything the command does, from Python',
        to: '/docs/use/python-api',
      },
      {
        title: 'IDL',
        command: 'riscv-udb idl',
        description: 'The language that describes instruction and CSR behavior',
        to: '/docs/idl',
      },
      {
        title: 'Data format',
        command: 'YAML + JSON Schema',
        description: 'How the records, conditions, and versions are written',
        to: '/docs/data',
      },
      {
        title: 'Schema reference',
        command: 'spec/schemas',
        description: 'Every field of every record kind',
        to: '/docs/schemas',
      },
    ],
  },
];

function Capabilities(): ReactNode {
  return (
    <section className={`${styles.section} ${styles.shaded}`}>
      <div className="container">
        <Heading as="h2" className={styles.sectionTitle}>
          What UDB does
        </Heading>
        {capabilities.map((group) => (
          <div key={group.title} className={styles.group}>
            <Heading as="h3" className={styles.groupTitle}>
              {group.title}
            </Heading>
            <div className={styles.capabilityGrid}>
              {group.items.map((item) => (
                <Link key={item.title} to={item.to} className={styles.card}>
                  <strong>{item.title}</strong>
                  {item.command && <code className={styles.command}>{item.command}</code>}
                  <span>{item.description}</span>
                </Link>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export default function Home(): ReactNode {
  const {siteConfig} = useDocusaurusContext();
  return (
    <Layout title={siteConfig.title} description={siteConfig.tagline}>
      <Hero />
      <main>
        <QuickStart />
        <Audiences />
        <Capabilities />
      </main>
    </Layout>
  );
}
