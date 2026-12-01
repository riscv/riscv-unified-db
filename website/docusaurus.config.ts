// Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
// SPDX-License-Identifier: BSD-3-Clause-Clear

import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';

const baseUrl = '/riscv-unified-db/';

const config: Config = {
  title: 'UDB — RISC-V Unified Database',
  tagline: 'The single source of truth for the RISC-V specification',
  favicon: 'img/udb-block.svg',

  future: {
    v4: true,
    faster: {
      gitEagerVcs: false,
    },
  },

  url: 'https://riscv.github.io',
  baseUrl,

  organizationName: 'riscv',
  projectName: 'riscv-unified-db',

  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',

  markdown: {
    hooks: {
      onBrokenMarkdownLinks: 'throw',
    },
  },

  i18n: {
    defaultLocale: 'en',
    locales: ['en'],
  },

  presets: [
    [
      'classic',
      {
        docs: {
          sidebarPath: './sidebars.ts',
          editUrl: 'https://github.com/riscv/riscv-unified-db/tree/main/doc/',
          showLastUpdateTime: true,
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      } satisfies Preset.Options,
    ],
  ],

  themeConfig: {
    announcementBar: {
      id: 'under_construction',
      content: `🚧 This documentation site is under active construction. See <a href="${baseUrl}docs/intro/doc-status">Documentation Status</a> for details.`,
      backgroundColor: '#ffa500',
      textColor: '#000000',
      isCloseable: true,
    },
    colorMode: {
      respectPrefersColorScheme: true,
    },
    navbar: {
      logo: {
        alt: 'UDB Logo',
        src: 'img/udb.svg',
      },
      items: [
        {
          type: 'dropdown',
          label: 'Getting Started',
          position: 'left',
          items: [
            {label: 'For Users', to: '/docs/getting-started/users'},
            {label: 'For Spec Writers', to: '/docs/getting-started/spec-writers'},
            {label: 'For Developers', to: '/docs/getting-started/developers'},
          ],
        },
        {
          type: 'dropdown',
          label: 'Documentation',
          position: 'left',
          items: [
            {label: 'Introduction', to: '/docs/intro/what-is-udb'},
            {label: 'Configurations', to: '/docs/concepts/configurations/overview'},
            {label: 'Data Format', to: '/docs/data'},
            {label: 'Tools', to: '/docs/tools/overview'},
            {label: 'Generators', to: '/docs/tools/generators'},
            {label: 'Schema Reference', to: '/docs/schemas'},
          ],
        },
        {
          label: 'IDL',
          to: '/docs/idl',
          position: 'left',
        },
        {
          label: 'Python API',
          to: '/docs/tools/python-api',
          position: 'left',
        },
        {
          label: 'Contributing',
          href: 'https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md',
          position: 'left',
        },
        {
          label: 'Get the Data',
          to: '/docs/getting-started/data',
          position: 'right',
        },
        {
          label: 'GitHub',
          href: 'https://github.com/riscv/riscv-unified-db',
          position: 'right',
        },
      ],
    },
    footer: {
      style: 'dark',
      links: [
        {
          title: 'Docs',
          items: [
            {label: 'Getting Started', to: '/docs/getting-started/users'},
            {label: 'Get the Data', to: '/docs/getting-started/data'},
            {label: 'Migrating from Ruby', to: '/docs/getting-started/migrating-from-ruby'},
            {label: 'IDL Language', to: '/docs/idl/overview'},
            {
              label: 'Contributing',
              href: 'https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md',
            },
          ],
        },
        {
          title: 'Project',
          items: [
            {
              label: 'GitHub',
              href: 'https://github.com/riscv/riscv-unified-db',
            },
            {
              label: 'Issues',
              href: 'https://github.com/riscv/riscv-unified-db/issues',
            },
            {
              label: 'Releases',
              href: 'https://github.com/riscv/riscv-unified-db/releases',
            },
            {
              label: 'License information',
              href: 'https://riscv.github.io/riscv-unified-db/reuse_bom.txt',
            },
            {
              label: 'Usage statistics',
              href: 'https://dhower-qc.github.io/udb-stats/riscv/riscv-unified-db/latest-report/report.html',
            },
          ],
        },
      ],
      copyright: `Copyright © ${new Date().getFullYear()} RISC-V International. Licensed under BSD-3-Clause-Clear. Built with Docusaurus.`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
      additionalLanguages: ['yaml', 'json', 'bash'],
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
