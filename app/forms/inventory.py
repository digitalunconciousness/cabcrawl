# Copyright Greybard Diagnostic and Design. AGPL-3.0 with an attribution term: see NOTICE.
"""Inventory forms."""

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DecimalField,
    IntegerField,
    SelectField,
    SelectMultipleField,
    StringField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    InputRequired,
    Length,
    NumberRange,
    Optional,
)

from app.services.inventory import ADJUSTMENTS


class InventoryItemForm(FlaskForm):
    """Create or edit an inventory item.

    The counts use InputRequired, not DataRequired, which treats 0 as missing (F-32). The
    category, location and image fields the views never saved are gone (F-33).
    """

    name = StringField("Name", validators=[DataRequired(), Length(max=200)])
    part_number = StringField("Part number", validators=[Optional(), Length(max=100)])
    description = TextAreaField("Description", validators=[Optional()])
    stock_quantity = IntegerField("In stock", validators=[InputRequired(), NumberRange(min=0)])
    minimum_stock = IntegerField("Reorder at", validators=[InputRequired(), NumberRange(min=0)])
    reorder_to = IntegerField("Order up to", validators=[Optional(), NumberRange(min=1)])
    unit_price = DecimalField("Unit price ($)", places=2,
                              validators=[Optional(), NumberRange(min=0)])
    supplier = StringField("Preferred supplier", validators=[Optional(), Length(max=200)])
    category = SelectField("Category", coerce=int, default=0, validators=[Optional()])
    unit = StringField("Unit", validators=[Optional(), Length(max=20)])
    serialized = BooleanField("Tracked one by one, each with a serial number")
    pack_size = IntegerField("Bought in packs of",
                             validators=[Optional(), NumberRange(min=1, max=100_000)])
    compatible_games = SelectMultipleField("Fits these machines", coerce=int,
                                           validators=[Optional()])
    notes = TextAreaField("Notes", validators=[Optional()])


class StockAdjustmentForm(FlaskForm):
    """Adjust inventory stock quantity."""

    adjustment_type = SelectField("What happened", choices=list(ADJUSTMENTS.items()),
                                  validators=[DataRequired()])
    quantity = IntegerField("Quantity", validators=[InputRequired(), NumberRange(min=0)])
    reason = StringField("Reason", validators=[Optional(), Length(max=200)])
