// Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
// SPDX-License-Identifier: BSD-3-Clause-Clear

import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';
import type {SidebarItemsGeneratorOption} from '@docusaurus/plugin-content-docs';

type SidebarItem = Awaited<ReturnType<SidebarItemsGeneratorOption>>[number];

// Show the current version of each schema first, and put older versions in one collapsed
// category. Each version's _category_.json names its current pages in customProps.current.
function schemaSidebar(items: SidebarItem[]): SidebarItem[] {
  return items.map((item) => {
    if (item.type !== 'category' || item.link?.type !== 'doc' || item.link.id !== 'schemas/index') {
      return item;
    }
    const current: SidebarItem[] = [];
    const older: SidebarItem[] = [];
    for (const version of item.items) {
      if (version.type !== 'category') continue;
      const names = (version.customProps?.current as string[] | undefined) ?? [];
      const isCurrent = (doc: SidebarItem) =>
        doc.type === 'doc' && names.includes(doc.id.split('/').pop() ?? '');
      current.push(...version.items.filter(isCurrent));
      const rest = version.items.filter((doc) => !isCurrent(doc));
      if (rest.length > 0) older.push({...version, items: rest, collapsed: true});
    }
    const name = (doc: SidebarItem) => (doc.type === 'doc' ? (doc.id.split('/').pop() ?? '') : '');
    current.sort((a, b) => name(a).localeCompare(name(b)));
    older.reverse();
    return {
      ...item,
      items: [
        ...current,
        {type: 'category', label: 'Older versions', collapsible: true, collapsed: true, items: older},
      ],
    };
  });
}


const config: Config = {
  title: 'UDB — RISC-V Unified Database',
  tagline: 'A machine-readable description of the RISC-V ISA',
  favicon: 'img/udb-block.svg',

  future: {
    v4: true,
    faster: {
      gitEagerVcs: false,
    },
  },

  url: 'https://riscv.github.io',
  baseUrl: '/riscv-unified-db/',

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
          sidebarItemsGenerator: async ({defaultSidebarItemsGenerator, ...args}) =>
            schemaSidebar(await defaultSidebarItemsGenerator(args)),
          editUrl: 'https://github.com/riscv/riscv-unified-db/edit/main/website/',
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
    colorMode: {
      respectPrefersColorScheme: true,
    },
    navbar: {
      logo: {
        alt: 'UDB Logo',
        src: 'img/udb.svg',
      },
      items: [
        {label: 'Get Started', to: '/docs/getting-started/users', position: 'left'},
        {label: 'Use UDB', to: '/docs/use', position: 'left'},
        {label: 'Write Data', to: '/docs/data/spec-writers', position: 'left'},
        {label: 'IDL', to: '/docs/idl', position: 'left'},
        {label: 'Develop', to: '/docs/develop/setup', position: 'left'},
        {label: 'Schemas', to: '/docs/schemas', position: 'left'},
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
          title: 'Start',
          items: [
            {label: 'Get Started', to: '/docs/getting-started/users'},
            {label: 'Get the Data', to: '/docs/getting-started/data'},
            {label: 'Migrating from Ruby', to: '/docs/getting-started/migrating-from-ruby'},
          ],
        },
        {
          title: 'Reference',
          items: [
            {label: 'Python API', to: '/docs/use/python-api'},
            {label: 'IDL', to: '/docs/idl'},
            {label: 'Schema Reference', to: '/docs/schemas'},
          ],
        },
        {
          title: 'Community',
          items: [
            {label: 'GitHub', href: 'https://github.com/riscv/riscv-unified-db'},
            {label: 'Issues', href: 'https://github.com/riscv/riscv-unified-db/issues'},
            {
              label: 'Contributing',
              href: 'https://github.com/riscv/riscv-unified-db/blob/main/CONTRIBUTING.md',
            },
          ],
        },
        {
          title: 'Project',
          items: [
            {label: 'Releases', href: 'https://github.com/riscv/riscv-unified-db/releases'},
            {
              label: 'License information',
              href: 'https://riscv.github.io/riscv-unified-db/reuse_bom.txt',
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
