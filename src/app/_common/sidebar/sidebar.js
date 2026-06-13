$(function () {

	/***********************************************
	*        Favorite Pages
	*    Lets users bookmark frequently used pages.
	*    Favorites are stored in localStorage and
	*    shown as a group at the top of the menu.
	***********************************************/

	var FAV_STORAGE_KEY = 'sidebar-favorites';
	var $sidebarMenu = $('#sidebar-menu');

	function readFavorites() {
		try {
			var raw = window.localStorage.getItem(FAV_STORAGE_KEY);
			var list = raw ? JSON.parse(raw) : [];
			return Array.isArray(list) ? list : [];
		} catch (e) {
			return [];
		}
	}

	function writeFavorites(list) {
		try {
			window.localStorage.setItem(FAV_STORAGE_KEY, JSON.stringify(list));
		} catch (e) {}
	}

	function favIndex(list, href) {
		for (var i = 0; i < list.length; i++) {
			if (list[i].href === href) {
				return i;
			}
		}
		return -1;
	}

	function isFavorited(href) {
		return favIndex(readFavorites(), href) !== -1;
	}

	function currentPage() {
		var page = window.location.pathname.split('/').pop();
		return page || 'index.html';
	}

	// A link points to a real, internal page when its href
	// ends with .html and is not an external (http) link.
	function isPageLink(href) {
		return !!href && /\.html$/i.test(href) && !/^https?:/i.test(href);
	}

	// Extract the visible label of a link, ignoring its icons / labels.
	function linkLabel($a) {
		var $clone = $a.clone();
		$clone.find('i, span.label').remove();
		return $.trim($clone.text());
	}

	// Extract the leading icon class of a link (e.g. "fa fa-home").
	// Falls back to a generic icon for links without one (nested items).
	function linkIcon($a) {
		var icon = '';
		$a.children('i.fa').each(function () {
			var cls = this.className;
			if (cls.indexOf('arrow') === -1 && cls.indexOf('sidebar-fav-toggle') === -1) {
				icon = $.trim(cls);
				return false;
			}
		});
		return icon || 'fa fa-file-o';
	}

	// Build the star toggle shown on every favoritable link.
	function makeFavToggle(href, active) {
		var title = active ? 'Remove from favorites' : 'Add to favorites';
		return $('<i></i>', {
			'class': 'fa sidebar-fav-toggle ' + (active ? 'fa-star is-fav' : 'fa-star-o'),
			'data-fav-href': href,
			'title': title,
			'aria-label': title,
			'role': 'button'
		});
	}

	// The favorites group lives at the very top of the menu and behaves
	// like any other metisMenu group (collapsible, highlightable).
	// It is created with the "open" class so it starts expanded, exactly
	// like the server-rendered active groups.
	var $favGroup = $(
		'<li class="sidebar-fav-group open">' +
			'<a href="">' +
				'<i class="fa fa-star"></i> Favorites' +
				'<i class="fa arrow"></i>' +
			'</a>' +
			'<ul class="sidebar-nav"></ul>' +
		'</li>'
	);
	$sidebarMenu.prepend($favGroup);

	// (Re)build the list of favorite links inside the group.
	function renderFavorites() {
		var list = readFavorites();
		var current = currentPage();
		var $list = $favGroup.children('.sidebar-nav').empty();
		var hasActive = false;

		$.each(list, function (i, item) {
			if (!item || !item.href) {
				return;
			}
			var active = item.href.split('/').pop() === current;
			if (active) {
				hasActive = true;
			}

			var $li = $('<li></li>');
			if (active) {
				$li.addClass('active');
			}

			var $a = $('<a></a>', { href: item.href });
			$a.append($('<i></i>', { 'class': item.icon || 'fa fa-file-o' }));
			$a.append(document.createTextNode(' ' + (item.label || item.href)));
			$a.append(makeFavToggle(item.href, true));

			$li.append($a);
			$list.append($li);
		});

		// Highlight the group when the current page is a favorite,
		// matching how other groups behave.
		$favGroup.toggleClass('active', hasActive);
		// Hide the whole group entirely when there are no favorites.
		$favGroup.toggle(list.length > 0);
	}

	// Add a star toggle to every internal page link in the menu
	// (skipping the favorites group, whose toggles are built above).
	function injectFavToggles() {
		$sidebarMenu.find('a').each(function () {
			var $a = $(this);
			if ($a.closest('.sidebar-fav-group').length) {
				return;
			}
			if ($a.children('.sidebar-fav-toggle').length) {
				return;
			}
			var href = $a.attr('href') || '';
			if (!isPageLink(href)) {
				return;
			}
			$a.append(makeFavToggle(href, isFavorited(href)));
		});
	}

	// Keep the star icons on the main menu in sync with the stored state.
	function syncFavToggles() {
		$sidebarMenu.find('.sidebar-fav-toggle').each(function () {
			var $toggle = $(this);
			if ($toggle.closest('.sidebar-fav-group').length) {
				return;
			}
			var fav = isFavorited($toggle.attr('data-fav-href'));
			var title = fav ? 'Remove from favorites' : 'Add to favorites';
			$toggle
				.toggleClass('fa-star is-fav', fav)
				.toggleClass('fa-star-o', !fav)
				.attr({ 'title': title, 'aria-label': title });
		});
	}

	injectFavToggles();
	renderFavorites();
	syncFavToggles();

	// Toggle favorite state. Delegated so it keeps working after the
	// favorites group is re-rendered. preventDefault/stopPropagation stop
	// the surrounding link from navigating or toggling its metisMenu group.
	$sidebarMenu.on('click', '.sidebar-fav-toggle', function (event) {
		event.preventDefault();
		event.stopPropagation();

		var href = $(this).attr('data-fav-href');
		if (!href) {
			return;
		}

		var list = readFavorites();
		var idx = favIndex(list, href);
		if (idx !== -1) {
			list.splice(idx, 1);
		} else {
			var $source = $sidebarMenu
				.find('a[href="' + href + '"]')
				.filter(function () {
					return !$(this).closest('.sidebar-fav-group').length;
				})
				.first();
			list.push({
				href: href,
				label: $source.length ? linkLabel($source) : href,
				icon: $source.length ? linkIcon($source) : 'fa fa-file-o'
			});
		}

		writeFavorites(list);
		renderFavorites();
		syncFavToggles();
	});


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
	
});