"""Complete User and Asset schema

Revision ID: 6e1fcdcf9a89
Revises: 6768659e8b0e
Create Date: 2026-11-20 11:07:50.682198

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# Identificativi della revisione usati da Alembic per mantenere la catena delle migrazioni
revision = '6e1fcdcf9a89'
down_revision = '6768659e8b0e'
branch_labels = None
depends_on = None


def upgrade():
    # Aggiornamento tabella assets: aggiunta brand, serial_missing, FK verso users e rinomina created_at
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('serial_missing', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )
        # Rinomina up_created_at -> created_at senza perdere eventuali dati già presenti
        batch_op.alter_column(
            'up_created_at',
            new_column_name='created_at',
            existing_type=mysql.DATETIME(),
            existing_nullable=True
        )
        batch_op.add_column(sa.Column('brand', sa.String(length=90), nullable=True))
        batch_op.add_column(sa.Column('assigned_user_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_assets_assigned_user_id'), ['assigned_user_id'], unique=False)
        # Nome esplicito della Foreign Key così da poterla rimuovere pulitamente in downgrade()
        batch_op.create_foreign_key(
            'fk_assets_assigned_user_id',
            'users',
            ['assigned_user_id'],
            ['id']
        )

    # Aggiornamento tabella users: aggiunta flag must_change_password e password_hash nullable all'attivazione
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('must_change_password', sa.Boolean(), server_default=sa.text('false'), nullable=False)
        )
        batch_op.alter_column(
            'password_hash',
            existing_type=mysql.VARCHAR(length=256),
            nullable=True
        )


def downgrade():
    # Ripristino tabella users allo stato della revisione precedente
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column(
            'password_hash',
            existing_type=mysql.VARCHAR(length=256),
            nullable=False
        )
        batch_op.drop_column('must_change_password')

    # Ripristino tabella assets allo stato della revisione precedente
    with op.batch_alter_table('assets', schema=None) as batch_op:
        batch_op.drop_constraint('fk_assets_assigned_user_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_assets_assigned_user_id'))
        batch_op.drop_column('assigned_user_id')
        batch_op.drop_column('brand')
        batch_op.alter_column(
            'created_at',
            new_column_name='up_created_at',
            existing_type=mysql.DATETIME(),
            existing_nullable=True
        )
        batch_op.drop_column('serial_missing')