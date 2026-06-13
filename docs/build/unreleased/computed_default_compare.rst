.. change::
    :tags: bug, autogenerate

    Improved the comparison of :class:`~sqlalchemy.schema.Computed` (generated
    column) server defaults used by autogenerate.  Differences that consist
    only of an enclosing pair of parentheses, redundant parentheses around a
    single token, surrounding whitespace or character case no longer emit a
    spurious "Computed default cannot be modified" warning, as these forms are
    commonly introduced when the expression is reflected from the database and
    do not represent an actual change.  Parentheses that affect evaluation
    order continue to be considered, so genuine changes to a computed
    expression are still detected.
