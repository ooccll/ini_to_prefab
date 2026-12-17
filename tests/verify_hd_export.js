'use strict';

// Run the installed HD parser and round-trip its output through the installed
// FlatBuffers compiler. Creator's project/AssetDB reads are supplied from disk.
// Usage: node tests/verify_hd_export.js <isolated.prefab|-> [project] [staged assets]
// Pass a candidate graph on stdin with "-". The JSON on stdout is decoded from
// the compiled .ccreator. No project files are written.

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const Module = require('node:module');
const os = require('node:os');
const path = require('node:path');

function assetDatabase(project, roots, scratch, source) {
    const imports = Object.create(null);
    // Legacy exporters index by UUID, while newer releases read Map.get(uuid).
    Object.defineProperty(imports, 'get', {value: uuid => imports[uuid]});
    const records = new Map();
    const metas = Object.create(null);
    const isUuid = uuid => /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(uuid || '');

    function register(uuid, file, root, meta, imported) {
        if (!uuid || records.has(uuid)) return;
        records.set(uuid, {file, root});
        imports[uuid] = [imported || file, meta];
    }

    function importJson(root, uuid, data) {
        if (root === path.join(project, 'assets')) {
            const imported = path.join(project, 'library', 'imports', uuid.slice(0, 2), uuid + '.json');
            if (fs.existsSync(imported)) return imported;
        }
        // Staged resources have not gone through Creator's importer yet. Supply
        // the relevant import record from the same metadata that would be imported.
        const file = path.join(scratch, uuid + '.json');
        fs.writeFileSync(file, JSON.stringify(data));
        return file;
    }

    // Self-contained scroll fixtures only use Creator's built-in sprite material.
    // Avoid indexing the whole game when the staged package supplies all other UUIDs.
    const required = new Set();
    JSON.parse(source.toString('utf8').replace(/^\uFEFF/, ''), (key, value) => {
        if (key === '__uuid__' && value !== 'eca5d2f2-8ef6-41c2-bbe6-f9c79d09c432') required.add(value);
        return value;
    });
    for (const root of roots) {
        for (const directory of ['Fonts', 'UIAtlas', 'UIAtlas2', 'Texture', 'Animation']) {
            if ([...required].every(uuid => records.has(uuid))) break;
            const base = path.join(root, directory);
            if (!fs.existsSync(base)) continue;
            for (const entry of fs.readdirSync(base, {withFileTypes: true, recursive: true})) {
                if (!entry.isFile() || !entry.name.endsWith('.meta')) continue;
                const metafile = path.join(entry.parentPath, entry.name);
                const file = metafile.slice(0, -'.meta'.length);
                if (!fs.existsSync(file) || !fs.statSync(file).isFile()) continue;
                const meta = JSON.parse(fs.readFileSync(metafile, 'utf8').replace(/^\uFEFF/, ''));
                if (!isUuid(meta.uuid) || records.has(meta.uuid)) continue;
                const ttf = meta.importer === 'ttf-font' &&
                    importJson(root, meta.uuid, {__type__: 'cc.TTFFont'});
                register(meta.uuid, file, root, meta, ttf);
                metas[meta.uuid] = {__subMetas__: meta.subMetas || {}};
                const isAtlas = file.toLowerCase().endsWith('.plist');
                for (const [name, frame] of Object.entries(meta.subMetas || {})) {
                    if (frame.importer !== 'sprite-frame' || !isUuid(frame.uuid) || records.has(frame.uuid)) continue;
                    const content = {
                        name,
                        texture: frame.rawTextureUuid || meta.rawTextureUuid || meta.uuid,
                        atlas: isAtlas ? meta.uuid : '',
                    };
                    const imported = importJson(root, frame.uuid, {__type__: 'cc.SpriteFrame', content});
                    register(frame.uuid, file, root, frame, imported);
                }
            }
        }
    }
    return {
        imports,
        _uuid2meta: metas,
        uuidToFspath: uuid => records.get(uuid)?.file,
        mountInfoByUuid: uuid => ({path: records.get(uuid)?.root || path.join(project, 'assets')}),
    };
}

function exportPrefab(source, project, stagedAssets) {
    const packageRoot = path.join(project, 'packages', 'creator-luacpp-support');
    const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'ini-hd-export-'));
    const cwd = process.cwd();
    const moduleLoad = Module._load;
    try {
        const roots = [stagedAssets, path.join(project, 'assets')].filter(Boolean);
        const assetdb = assetDatabase(project, roots, scratch, source);
        const profile = JSON.parse(fs.readFileSync(path.join(project, 'settings', 'project.json'), 'utf8'));
        global.Editor = {
            Project: {path: project},
            url: () => packageRoot,
            remote: {assetdb, Profile: {load: () => ({data: profile})}},
            log() {},
            warn: (...args) => console.error(...args),
            error: (...args) => { throw Error(args.join(' ')); },
        };
        const fireFs = {...fs, ensureDirSync: directory => fs.mkdirSync(directory, {recursive: true})};
        Module._load = function (name, ...args) {
            // Creator provides iconv-lite to its plugins. A standalone Windows
            // Node installation also ships it with npm, outside the project.
            if (name === 'iconv-lite') {
                const filename = require.resolve(name, {paths: [
                    packageRoot, path.join(path.dirname(process.execPath), 'node_modules', 'npm'),
                ]});
                return moduleLoad.call(this, filename, ...args);
            }
            return name === 'fire-fs' ? fireFs : moduleLoad.call(this, name, ...args);
        };
        const parse = require(path.join(packageRoot, 'core', 'parser', 'ConvertFireToJson.js'));
        process.chdir(scratch);
        fs.writeFileSync('Candidate.prefab', source);
        parse(['Candidate.prefab'], 'creator', 'parser', assetdb.imports, false);

        const flatc = path.join(packageRoot, 'bin', process.platform === 'win32' ? 'flatc.exe' : 'flatc');
        const schema = path.join(packageRoot, 'CreatorReader.fbs');
        execFileSync(flatc, ['-b', '-o', 'wire', schema, 'parser/Candidate.prefab.json']);
        execFileSync(flatc, ['-t', '--strict-json', '--raw-binary', '-o', 'decoded',
            schema, '--', 'wire/Candidate.prefab.ccreator']);
        return fs.readFileSync('decoded/Candidate.prefab.json', 'utf8');
    } finally {
        Module._load = moduleLoad;
        process.chdir(cwd);
        fs.rmSync(scratch, {recursive: true, force: true});
    }
}

const [, , input, projectArg = 'M:/jx3ue/JX3Client/Tools/CocosCreator/project_hd', stagedArg] = process.argv;
if (!input) {
    console.error('Usage: node tests/verify_hd_export.js <isolated.prefab|-> [project] [staged assets]');
    process.exitCode = 2;
} else {
    const project = path.resolve(projectArg);
    const stagedAssets = stagedArg && path.resolve(stagedArg);
    process.stdout.write(exportPrefab(fs.readFileSync(input === '-' ? 0 : input), project, stagedAssets));
}
