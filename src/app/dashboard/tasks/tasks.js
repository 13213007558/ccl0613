$(function() {

	$('.actions-list > li').on('click', '.check', function(e){
		e.preventDefault();

		$(this).parents('.tasks-item')
		.find('.checkbox')
		.prop("checked",  true);

		removeActionList();
	});

	$('.tasks').on('submit', '.task-add-form', function(e){
		e.preventDefault();

		var $input = $(this).find('.task-add-input');
		var title = $.trim($input.val());

		if ( ! title ) {
			return;
		}

		var $item = $(
			'<li class="item">' +
				'<div class="item-row">' +
					'<div class="item-col item-col-title">' +
						'<label>' +
							'<input class="checkbox" type="checkbox"> ' +
							'<span></span>' +
						'</label>' +
					'</div>' +
				'</div>' +
			'</li>'
		);

		$item.find('span').text(title);

		$(this).closest('.tasks').find('.item-list').append($item);

		$input.val('').focus();
	});

});