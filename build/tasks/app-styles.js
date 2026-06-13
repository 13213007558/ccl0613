var path = require('path');
var config = require('../../config/');
var sass = require('gulp-sass')(require('sass'));

module.exports.task = function(gulp, plugins, paths) {
	return function app_styles() {
		var includePaths = [
			path.resolve( config.srcDir ),
			path.resolve( config.npmDir ),
		];

		return gulp.src(paths.app.styles)
			.pipe(plugins.concat('app.scss'))
			.pipe(
				sass({
					includePaths: includePaths,
					loadPaths: includePaths
				})
				.on('error', sass.logError)
			)
			.pipe(plugins.autoprefixer())
			// TODO minify
			.pipe(gulp.dest(config.destDir + '/css'))
			.pipe(plugins.connect.reload())
			.on( 'error', sass.logError );
	};
};
