import type { FMContext } from '@/context/types';

/**
 * The target file's objects of one catalog `rosterKind`. `complete` is true when
 * `names` holds every object of the kind (the solution's table_occurrences.index,
 * written from the whole file's XML export), false when it holds only some
 * (CONTEXT.json lists the tables of the current layout's fields); only a complete
 * roster can show that a name is missing. `aliases` maps a lower-cased name that
 * is not an object of the kind but stands for one (a table occurrence) to that
 * object's name; `aliasWords` says what such a name is.
 */
export interface Roster {
  names: string[];
  complete: boolean;
  aliases: Record<string, string>;
  aliasWords: string;
}

/** Rosters keyed by catalog `rosterKind`. */
export type ConversionRosters = Record<string, Roster>;

/**
 * The `Table` roster from what the agent has about the file: the rows of the
 * solution's table_occurrences.index (TOName|TOID|BaseTableName|...; complete)
 * and CONTEXT.json's `tables[*].base_table` (partial). Null when neither has any.
 * Mirrors agent/scripts/catalog_emit.py `base_table_roster`.
 */
export function baseTableRoster(
  context: FMContext | null,
  tableOccurrences: string[][] | null,
): Roster | null {
  const names: string[] = [];
  const aliases: Record<string, string> = {};
  let complete = false;
  for (const row of tableOccurrences ?? []) {
    const base = (row[2] ?? '').trim();
    if (row.length >= 3 && base) {
      names.push(base);
      aliases[(row[0] ?? '').trim().toLowerCase()] = base;
      complete = true;
    }
  }
  for (const [key, info] of Object.entries(context?.tables ?? {})) {
    const base = (info.base_table ?? '').trim();
    if (base) {
      names.push(base);
      aliases[(info.to ?? key).trim().toLowerCase()] = base;
    }
  }
  if (names.length === 0) return null;
  const lower = new Set(names.map(n => n.toLowerCase()));
  for (const k of Object.keys(aliases)) if (lower.has(k)) delete aliases[k];
  const unique = [...new Map(names.map(n => [n, n])).values()]
    .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  return { names: unique, complete, aliases, aliasWords: 'table occurrence' };
}

export interface UnresolvedRef {
  type: 'layout' | 'field' | 'script';
  name: string;
}

/**
 * Resolves names to IDs using CONTEXT.json data.
 * Falls back to returning 0 when no match is found,
 * and tracks the unresolved reference for reporting.
 */
export interface IdResolver {
  resolveLayout(name: string): { id: number; name: string };
  resolveField(tableField: string): { table: string; fieldId: number; fieldName: string };
  resolveScript(name: string): { id: number; name: string };
  /** Returns all references that could not be resolved (id=0) */
  getUnresolved(): UnresolvedRef[];
  /** Records a conversion warning raised while emitting a step */
  addWarning(line: number, message: string): void;
  /** Returns the conversion warnings recorded so far */
  getWarnings(): { line: number; message: string }[];
  /**
   * The target file's objects of a catalog `rosterKind`, or null when unknown.
   * Optional: a resolver without it checks no names.
   */
  roster?(kind: string): Roster | null;
}

export function createIdResolver(
  context: FMContext | null,
  rosters: ConversionRosters | null = null,
): IdResolver {
  const unresolved: UnresolvedRef[] = [];
  const warnings: { line: number; message: string }[] = [];

  return {
    resolveLayout(name: string) {
      if (!context?.layouts) {
        unresolved.push({ type: 'layout', name });
        return { id: 0, name };
      }
      const layout = context.layouts[name];
      if (layout) return { id: layout.id, name };
      // Case-insensitive search
      for (const [lName, lData] of Object.entries(context.layouts)) {
        if (lName.toLowerCase() === name.toLowerCase()) {
          return { id: lData.id, name: lName };
        }
      }
      unresolved.push({ type: 'layout', name });
      return { id: 0, name };
    },

    resolveField(tableField: string) {
      const sep = tableField.indexOf('::');
      if (sep < 0) {
        unresolved.push({ type: 'field', name: tableField });
        return { table: '', fieldId: 0, fieldName: tableField };
      }

      const table = tableField.substring(0, sep).trim();
      const field = tableField.substring(sep + 2).trim();

      if (!context?.tables) {
        unresolved.push({ type: 'field', name: tableField });
        return { table, fieldId: 0, fieldName: field };
      }

      // Search tables by TO name (key or .to field)
      for (const [toKey, tData] of Object.entries(context.tables)) {
        const toName = tData.to ?? toKey;
        if (toKey === table || toName === table
            || toKey.toLowerCase() === table.toLowerCase()
            || toName.toLowerCase() === table.toLowerCase()) {
          const fData = tData.fields[field];
          if (fData) return { table: tData.to, fieldId: fData.id, fieldName: field };
          // Case-insensitive field search
          for (const [fName, fInfo] of Object.entries(tData.fields)) {
            if (fName.toLowerCase() === field.toLowerCase()) {
              return { table: tData.to, fieldId: fInfo.id, fieldName: fName };
            }
          }
          // Found table but not field
          unresolved.push({ type: 'field', name: tableField });
          return { table: tData.to, fieldId: 0, fieldName: field };
        }
      }

      unresolved.push({ type: 'field', name: tableField });
      return { table, fieldId: 0, fieldName: field };
    },

    resolveScript(name: string) {
      if (!context?.scripts) {
        unresolved.push({ type: 'script', name });
        return { id: 0, name };
      }
      const script = context.scripts[name];
      if (script) return { id: script.id, name };
      // Case-insensitive
      for (const [sName, sData] of Object.entries(context.scripts)) {
        if (sName.toLowerCase() === name.toLowerCase()) {
          return { id: sData.id, name: sName };
        }
      }
      unresolved.push({ type: 'script', name });
      return { id: 0, name };
    },

    getUnresolved() {
      return unresolved;
    },

    addWarning(line: number, message: string) {
      warnings.push({ line, message });
    },

    getWarnings() {
      return warnings;
    },

    roster(kind: string) {
      return rosters?.[kind] ?? null;
    },
  };
}
