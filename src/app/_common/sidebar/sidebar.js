$(function () {

	$('#sidebar-menu, #customize-menu').metisMenu({
		activeClass: 'open'
	});


	$('#sidebar-collapse-btn').on('click', function(event){
		event.preventDefault();

		$("#app").toggleClass("sidebar-open");
	});

	$("#sidebar-overlay").on('click', function() {
		$("#app").removeClass("sidebar-open");
	});

	if ($.browser.mobile) {
		var $appContainer = $('#app ');
		var $mobileHandle = $('#sidebar-mobile-menu-handle ');

		$mobileHandle.swipe({
			swipeLeft: function() {
				if($appContainer.hasClass("sidebar-open")) {
					$appContainer.removeClass("sidebar-open");
				}
			},
			swipeRight: function() {
				if(!$appContainer.hasClass("sidebar-open")) {
					$appContainer.addClass("sidebar-open");
				}
			},
			// excludedElements: "button, input, select, textarea, .noSwipe, table",
			triggerOnTouchEnd: false
		});
	}

	// =====================
	// Favorites feature
	// =====================
	var FAVORITES_KEY = 'sidebarFavorites';

	function getFavorites() {
		try {
			return JSON.parse(localStorage.getItem(FAVORITES_KEY)) || [];
		} catch (e) {
			return [];
		}
	}

	function saveFavorites(favs) {
		localStorage.setItem(FAVORITES_KEY, JSON.stringify(favs));
	}

	function isFavorite(href) {
		return getFavorites().some(function(f) { return f.href === href; });
	}

	function addFavorite(item) {
		var favs = getFavorites();
		if (!favs.some(function(f) { return f.href === item.href; })) {
			favs.push(item);
			saveFavorites(favs);
		}
	}

	function removeFavorite(href) {
		var favs = getFavorites().filter(function(f) { return f.href !== href; });
		saveFavorites(favs);
	}

	// Build page registry: map href -> {label, icon}
	var pageRegistry = {};
	$('#sidebar-menu').find('a').each(function() {
		var $a = $(this);
		var href = $a.attr('href');
		// Skip empty, hash-only, and external links
		if (!href || href === '' || href === '#' || href.indexOf('http') === 0) return;
		// Skip if this <a> has a sibling .sidebar-nav (parent item)
		if ($a.siblings('.sidebar-nav').length) return;

		var label = $.trim($a.text());
		// Try to find icon class from the closest <i> with fa-* class
		var $icon = $a.children('i[class*="fa-"]').first();
		var iconClass = $icon.length ? $icon.attr('class').match(/fa[\w-]+/g) : [];
		// iconClass[0] is "fa", iconClass[1] is the specific icon like "fa-home"
		var icon = (iconClass && iconClass.length >= 2) ? iconClass[1] : 'fa-file-text-o';

		pageRegistry[href] = { label: label, icon: icon, href: href };
	});

	// Add star toggle buttons to each navigable menu item
	$('#sidebar-menu').find('a').each(function() {
		var $a = $(this);
		var href = $a.attr('href');
		if (!href || href === '' || href === '#' || href.indexOf('http') === 0) return;
		if ($a.siblings('.sidebar-nav').length) return;

		var starred = isFavorite(href);
		var $star = $('<span class="fav-star' + (starred ? ' is-fav' : '') + '" title="Add to favorites"><i class="fa fa-star"></i></span>');
		$a.append($star);
	});

	// Star click handler (delegated)
	$('#sidebar-menu').on('click', '.fav-star', function(e) {
		e.preventDefault();
		e.stopPropagation();

		var $star = $(this);
		var $a = $star.closest('a');
		var href = $a.attr('href');
		var info = pageRegistry[href];
		if (!info) return;

		if ($star.hasClass('is-fav')) {
			$star.removeClass('is-fav');
			removeFavorite(href);
		} else {
			$star.addClass('is-fav');
			addFavorite(info);
		}
		renderFavorites();
	});

	// Render favorites section
	function renderFavorites() {
		var favs = getFavorites();
		var $container = $('#sidebar-favorites');
		var $list = $('#sidebar-favorites-list');
		$list.empty();

		if (favs.length === 0) {
			$container.hide();
			return;
		}

		$container.show();

		// Detect current page href for highlighting
		var currentHref = window.location.pathname.split('/').pop() || 'index.html';

		$.each(favs, function(i, fav) {
			var isActive = fav.href === currentHref;
			var $li = $('<li' + (isActive ? ' class="active"' : '') + '>' +
				'<a href="' + fav.href + '">' +
				'<i class="fa ' + fav.icon + '"></i> ' + fav.label +
				'<span class="fav-remove" title="Remove from favorites"><i class="fa fa-times"></i></span>' +
				'</a></li>');
			$list.append($li);
		});
	}

	// Remove from favorites (delegated on favorites list)
	$('#sidebar-favorites-list').on('click', '.fav-remove', function(e) {
		e.preventDefault();
		e.stopPropagation();

		var $li = $(this).closest('li');
		var href = $li.find('a').attr('href');
		removeFavorite(href);

		// Also un-star in main menu
		$('#sidebar-menu').find('a[href="' + href + '"] .fav-star').removeClass('is-fav');

		renderFavorites();
	});

	// Initial render
	renderFavorites();

});