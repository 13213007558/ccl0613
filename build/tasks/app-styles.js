var path = require('path');
var config = require('../../config/');

module.exports.task = function(gulp, plugins, paths) {
	// Use Dart Sass instead of node-sass (node-sass doesn't support arm64)
	plugins.sass.compiler = require('sass');
	plugins.sass.logError = plugins.sass.logError || function(err) { console.error(err); this.emit('end'); };

	return function app_styles() {
		return gulp.src(paths.app.styles)
			.pipe(plugins.concat('app.scss'))
			.pipe(
				plugins.sass({
					includePaths: [
						path.resolve( config.srcDir ),
						path.resolve( config.npmDir ),
					]
				})
				.on('error', plugins.sass.logError)
			)
			.pipe(plugins.autoprefixer())
			// TODO minify
			.pipe(gulp.dest(config.destDir + '/css'))
			.pipe(plugins.connect.reload())
			.on( 'error', plugins.sass.logError );
	};
};
