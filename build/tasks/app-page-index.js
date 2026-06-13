
var path = require('path');
var glob = require('glob');
var fs = require('fs-extra');

var frontMatter = require('front-matter');
var handlebars = require('handlebars');

var config = require('../../config');

/*
	Generates dist/page-index.html: an auto-generated listing of every
	built page, grouped by source section. The list is derived from the
	source *-page.hbs files on every build, so it never goes stale.

	Links use the same flat filename rule as the app-pages task
	(strip the "-page" suffix, output ".html", flatten to dist root),
	so each link points at the real file in dist.
*/

var indexTemplate =
'<!DOCTYPE html>\n' +
'<html lang="en">\n' +
'<head>\n' +
'	<meta charset="utf-8">\n' +
'	<meta name="viewport" content="width=device-width, initial-scale=1">\n' +
'	<title>Page Index ({{total}} pages)</title>\n' +
'	<style>\n' +
'		body { font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif; margin: 0; padding: 2rem; color: #2a2f36; background: #f5f6f8; }\n' +
'		h1 { margin: 0 0 .25rem; font-size: 1.5rem; }\n' +
'		.meta { color: #8a929c; font-size: .85rem; margin-bottom: 2rem; }\n' +
'		.group { background: #fff; border: 1px solid #e3e6ea; border-radius: 6px; margin-bottom: 1.25rem; overflow: hidden; }\n' +
'		.group > h2 { font-size: 1rem; margin: 0; padding: .75rem 1rem; background: #fafbfc; border-bottom: 1px solid #e3e6ea; }\n' +
'		.group > h2 .count { color: #8a929c; font-weight: normal; font-size: .8rem; margin-left: .4rem; }\n' +
'		ul { list-style: none; margin: 0; padding: 0; }\n' +
'		li { border-bottom: 1px solid #f0f1f3; }\n' +
'		li:last-child { border-bottom: 0; }\n' +
'		li a { display: flex; justify-content: space-between; align-items: center; gap: 1rem; padding: .6rem 1rem; text-decoration: none; color: #2a6fdb; }\n' +
'		li a:hover { background: #f5f8ff; }\n' +
'		li a .file { color: #8a929c; font-size: .8rem; font-family: SFMono-Regular, Menlo, Consolas, monospace; }\n' +
'	</style>\n' +
'</head>\n' +
'<body>\n' +
'	<h1>Page Index</h1>\n' +
'	<p class="meta">{{total}} pages &middot; auto-generated on {{generatedAt}}</p>\n' +
'{{#each groups}}\n' +
'	<section class="group">\n' +
'		<h2>{{this.name}}<span class="count">{{this.count}}</span></h2>\n' +
'		<ul>\n' +
'{{#each this.items}}\n' +
'			<li><a href="{{this.href}}"><span class="label">{{this.label}}</span><span class="file">{{this.href}}</span></a></li>\n' +
'{{/each}}\n' +
'		</ul>\n' +
'	</section>\n' +
'{{/each}}\n' +
'</body>\n' +
'</html>\n';

module.exports.task = function (gulp, plugins, paths) {

	return function app_page_index(done) {

		// All page sources (same glob the app-pages task builds from)
		var files = glob.sync(paths.app.pages);

		var entries = files.map(function (filePath) {

			var fm = frontMatter(fs.readFileSync(filePath, 'utf8')).attributes || {};

			// Flat output name: same rule as app-pages (strip "-page", ".html")
			var name = path.basename(filePath, '.hbs').replace('-page', '');
			var href = name + '.html';

			// Group from the source section: app/<section>/... or auth/...
			var segments = path.relative(config.srcDir, filePath).split(/[\\/]/);
			var groupKey = (segments[0] === 'app' && segments.length > 2)
				? segments[1]
				: segments[0];

			// Per-page label: front matter title, else pagename, else filename
			var label = fm.title || fm.pagename || name;

			return {
				group: humanize(groupKey),
				label: humanize(label),
				href: href
			};
		});

		// Bucket entries by group
		var buckets = {};
		entries.forEach(function (entry) {
			(buckets[entry.group] = buckets[entry.group] || []).push(entry);
		});

		// Sorted groups, each with sorted items
		var groups = Object.keys(buckets).sort().map(function (name) {
			var items = buckets[name].sort(function (a, b) {
				return a.label.localeCompare(b.label);
			});
			return { name: name, count: items.length, items: items };
		});

		var html = handlebars.compile(indexTemplate)({
			groups: groups,
			total: entries.length,
			generatedAt: new Date().toISOString()
		});

		fs.outputFileSync(path.join(config.destDir, 'page-index.html'), html);

		done();
	};

};


/********************************************
*				Utils
*********************************************/

function humanize(value) {
	return String(value)
		.split(/[-_/\s]+/)
		.filter(Boolean)
		.map(function (word) {
			return word.charAt(0).toUpperCase() + word.slice(1);
		})
		.join(' ');
}
